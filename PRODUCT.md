# Product

<!-- impeccable:product-schema 1 -->

> Inferred record. The design interview was not held in the session that wrote this file; every
> fact below is taken from the project's own documents (CLAUDE.md, docs/*, the Phase 1–4 briefs)
> and is marked *(inferred)* where it goes beyond them. Confirm or correct it with the owner.

## Platform

web

## Users

* Teachers and teaching staff at Greek and English-speaking secondary and higher-education
  institutions who check submitted coursework for similarity to sources and, where a validated
  model exists, for linguistic characteristics associated with AI-generated text.
* Institution administrators who manage accounts, classrooms, repositories, retention and models.
* Platform administrators who manage institutions and accounts (no implicit document access).
* Students never log in; they appear only as pseudonymous identifiers.

## Product Purpose

AcademicGuard AI produces evidence for a human reviewer: where a submission overlaps indexed
sources, which passages are quoted or cited, what integrity anomalies were found in the file, and,
only when a model has been validated for the language, which passages a model associates with
AI-generated text. Success is a teacher reaching an informed, documented judgement quickly, with
every number traceable to stored evidence and every unavailable engine stated as unavailable.

## Positioning

An independently designed integrity tool whose reports refuse to over-claim: no combined "risk"
score, no AI percentage without a validated model and published false-positive rates, no
substitute numbers when an engine is unavailable, and first-class Greek support.

## Operating Context

* Used at a desk during marking periods, often in long sessions over many submissions *(inferred)*.
* Documents: PDF, DOCX, TXT, RTF and pasted text, in Greek and English.
* Workflow: classroom → assignment → submissions → analysis → report review → teacher notes →
  exported summary for an institutional process run by people, never by the system.

## Capabilities and Constraints

* Similarity (exact and approximate, local repositories) is implemented; external web/translated
  providers are not configured.
* AI-writing detection: engine implemented, no validated model (English candidate failed its
  out-of-distribution criterion; Greek insufficient data). The UI must show `model_unavailable`.
* Integrity inspection of files is implemented.
* Interface languages: English and Greek; interface language never changes analysis.
* Terminology must stay neutral: "consistent with", "indication", never "cheated", "plagiarised by".

## Evidence on Hand

Only real database records. There are no customer testimonials, usage statistics or validated AI
accuracy figures; none may be invented.

## Product Principles

1. Evidence before verdicts: show the passage, the source and the method, not a judgement.
2. Unavailable is a state, not a zero.
3. Separate engines stay separate: similarity, AI writing and integrity are never combined.
4. Privacy by default: pseudonymous students, scoped access, no document text in logs.
5. Bilingual parity: Greek is a first-class language, not a translation afterthought.

## Accessibility & Inclusion

WCAG 2.2 AA practices (keyboard, focus, contrast, reduced motion, non-colour status). No
certification is claimed.
