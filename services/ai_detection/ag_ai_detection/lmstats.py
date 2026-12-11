"""Token statistics of a text under a pair of open language models (``lmstats-1``).

These are the inputs of the ``aidetect-2`` detector family. The SAME function is used to build the
training and evaluation data (``ml/pipeline``) and for inference in the application, so a detector is
always applied to the statistics it was calibrated on.

Two models are used: an observer (a base model) and a performer (the instruction-tuned model of the
same family). The models are named by repository and pinned revision. Per window, averaged over the
predicted tokens:

* ``nll_obs`` and ``nll_perf``: mean negative log-likelihood of the actual next token under each model.
* ``xent_obs_perf``: mean cross-entropy ``-sum_v p_obs(v) log p_perf(v)``, the Binoculars denominator.
* ``ent_obs`` and ``ent_perf``: mean entropy of each model's next-token distribution.
* ``bino = nll_perf / xent_obs_perf``: the Binoculars score (Hans et al. 2024). Low values are AI-like.
* ``fdg_obs``: Fast-DetectGPT analytic curvature (Bao et al. 2024), with the observer as both the
  reference and the scoring model. ``fdg_perf_obs`` uses the performer as the reference instead.
* ``nll_std_obs``: standard deviation of the token NLL under the observer.
* ``logrank_obs``: mean ``log(1 + rank)`` of the actual token under the observer.
* ``top1_obs`` and ``top10_obs``: the share of tokens that are the observer's top-1, or in its top 10.

The text is first normalised with the Phase 1 ``ai_inference`` profile: NFC, exotic spaces unified,
invisible format characters removed. This undoes zero-width and similar edits, which otherwise change
the tokenisation (see NormDetect, 2026).

This module needs ``torch`` and ``transformers``. They are imported only when a scorer is created, so
the rest of the package works without them. The statistics describe how predictable the text is to
these models. They do not identify an author or a tool.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from ag_language import AI_INFERENCE, normalize

FEATURES_VERSION = "lmstats-1"
FEATURE_NAMES = ("nll_obs", "nll_perf", "xent_obs_perf", "ent_obs", "ent_perf", "bino", "fdg_obs", "fdg_perf_obs",
                 "nll_std_obs", "logrank_obs", "top1_obs", "top10_obs")


@dataclass(frozen=True)
class LMPairConfig:
    observer: str
    observer_revision: str
    performer: str
    performer_revision: str
    max_tokens: int = 640
    chunk: int = 64
    version: str = FEATURES_VERSION
    extra: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"observer": self.observer, "observer_revision": self.observer_revision, "performer": self.performer,
                "performer_revision": self.performer_revision, "max_tokens": self.max_tokens, "chunk": self.chunk,
                "version": self.version}

    @classmethod
    def from_dict(cls, d: dict) -> LMPairConfig:
        if d.get("version") != FEATURES_VERSION:
            raise ValueError(f"unsupported feature version {d.get('version')!r}")
        return cls(observer=d["observer"], observer_revision=d["observer_revision"], performer=d["performer"],
                   performer_revision=d["performer_revision"], max_tokens=int(d["max_tokens"]), chunk=int(d["chunk"]))


class LMScorer:
    """Loads the two models once (CPU, bfloat16) and computes ``FEATURE_NAMES`` for a text."""

    def __init__(self, config: LMPairConfig, observer_path: str, performer_path: str, threads: int | None = None):
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        if threads:
            torch.set_num_threads(threads)
        self.config = config
        self._torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(observer_path)
        self.observer = AutoModelForCausalLM.from_pretrained(observer_path, dtype=torch.bfloat16).eval()
        self.performer = AutoModelForCausalLM.from_pretrained(performer_path, dtype=torch.bfloat16).eval()

    def features(self, text: str, only_binoculars: bool = False) -> dict[str, float] | None:
        """Statistics for one window, or None if it has fewer than 3 tokens. ``only_binoculars`` computes just
        ``nll_perf``, ``xent_obs_perf`` and ``bino`` (the same operations, so the same values) and is faster."""
        torch = self._torch
        t = normalize(text, AI_INFERENCE).text
        x = self.tokenizer(t, return_tensors="pt", truncation=True, max_length=self.config.max_tokens)["input_ids"]
        if x.shape[1] < 3:
            return None
        with torch.inference_mode():
            lo_all = self.observer(x).logits[0, :-1]
            lp_all = self.performer(x).logits[0, :-1]
            if only_binoculars:
                return binoculars_statistics(torch, lo_all, lp_all, x[0, 1:], self.config.chunk)
            return token_statistics(torch, lo_all, lp_all, x[0, 1:], self.config.chunk)


def binoculars_statistics(torch, lo_all, lp_all, y_all, chunk: int = 64) -> dict[str, float]:
    """``nll_perf``, ``xent_obs_perf`` and ``bino`` only, computed exactly as in ``token_statistics``."""
    tok_perf, xent = [], []
    for s0 in range(0, y_all.numel(), chunk):
        lso = torch.log_softmax(lo_all[s0:s0 + chunk].float(), -1)
        lsp = torch.log_softmax(lp_all[s0:s0 + chunk].float(), -1)
        y = y_all[s0:s0 + chunk]
        po = lso.exp()
        tok_perf.append(-lsp.gather(1, y[:, None])[:, 0])
        xent.append(-(po * lsp).sum(-1))
    tp, xe = torch.cat(tok_perf), torch.cat(xent)
    out = {"nll_perf": tp.mean().item(), "xent_obs_perf": xe.mean().item(), "bino": (tp.mean() / xe.mean()).item()}
    if not all(math.isfinite(v) for v in out.values()):
        raise ValueError("non-finite token statistic")
    return out


def token_statistics(torch, lo_all, lp_all, y_all, chunk: int = 64) -> dict[str, float]:
    """The statistics from the two models' next-token logits (positions x vocabulary) and the actual
    next tokens. Positions are processed in chunks so the full-vocabulary tensors stay small."""
    acc: dict[str, list] = {k: [] for k in ("tok_obs", "tok_perf", "xent", "ent_o", "ent_p", "mu_oo", "var_oo",
                                             "mu_po", "var_po", "rank")}
    for s0 in range(0, y_all.numel(), chunk):
        lo = lo_all[s0:s0 + chunk].float()
        lp = lp_all[s0:s0 + chunk].float()
        y = y_all[s0:s0 + chunk]
        lso = torch.log_softmax(lo, -1)
        lsp = torch.log_softmax(lp, -1)
        po = lso.exp()
        pp = lsp.exp()
        acc["tok_obs"].append(-lso.gather(1, y[:, None])[:, 0])
        acc["tok_perf"].append(-lsp.gather(1, y[:, None])[:, 0])
        acc["xent"].append(-(po * lsp).sum(-1))
        acc["ent_o"].append(-(po * lso).sum(-1))
        acc["ent_p"].append(-(pp * lsp).sum(-1))
        l2 = lso.pow(2)
        m = (po * lso).sum(-1)
        acc["mu_oo"].append(m)
        acc["var_oo"].append((po * l2).sum(-1) - m.pow(2))
        m = (pp * lso).sum(-1)
        acc["mu_po"].append(m)
        acc["var_po"].append((pp * l2).sum(-1) - m.pow(2))
        acc["rank"].append((lso > lso.gather(1, y[:, None])).sum(-1).float())
    a = {k: torch.cat(v) for k, v in acc.items()}
    ll = -a["tok_obs"]
    rank = a["rank"]
    out = {
        "nll_obs": a["tok_obs"].mean().item(), "nll_perf": a["tok_perf"].mean().item(),
        "xent_obs_perf": a["xent"].mean().item(), "ent_obs": a["ent_o"].mean().item(),
        "ent_perf": a["ent_p"].mean().item(), "bino": (a["tok_perf"].mean() / a["xent"].mean()).item(),
        "fdg_obs": ((ll - a["mu_oo"]).sum() / a["var_oo"].sum().sqrt()).item(),
        "fdg_perf_obs": ((ll - a["mu_po"]).sum() / a["var_po"].sum().sqrt()).item(),
        "nll_std_obs": a["tok_obs"].std().item(), "logrank_obs": torch.log1p(rank).mean().item(),
        "top1_obs": (rank == 0).float().mean().item(), "top10_obs": (rank < 10).float().mean().item(),
    }
    if not all(math.isfinite(v) for v in out.values()):
        raise ValueError("non-finite token statistic")
    return out
