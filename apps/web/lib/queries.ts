"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type {
  AboutOut,
  AiWritingResultList,
  AiWritingResultOut,
  AnalysesOut,
  AssignmentOut,
  BlockOut,
  CapabilityOut,
  LimitsOut,
  ClassroomOut,
  CoverageStatus,
  DocumentList,
  DocumentOut,
  HealthOut,
  IntegrityReport,
  ModelOut,
  RepositoryList,
  ReviewOut,
  RevisionOut,
  SimMatch,
  SimilarityRunList,
  StudentOut,
  SubmissionOut,
} from "./types";

export const keys = {
  documents: (p: object = {}) => ["documents", p] as const,
  document: (id: string) => ["document", id] as const,
};

function qs(params: Record<string, string | number | boolean | undefined | null>) {
  const s = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") s.set(k, String(v));
  const out = s.toString();
  return out ? `?${out}` : "";
}

export function useDocuments(p: { classroom_id?: string; assignment_id?: string; limit?: number; offset?: number } = {}, poll = false) {
  return useQuery({
    queryKey: keys.documents(p),
    queryFn: () => api<DocumentList>(`/documents${qs({ limit: 50, ...p })}`),
    refetchInterval: poll ? 3000 : false,
  });
}

/** Polls while processing is still running (real job status from the server). */
export function useDocument(id: string | undefined) {
  return useQuery({
    queryKey: keys.document(id ?? ""),
    queryFn: () => api<DocumentOut>(`/documents/${id}`),
    enabled: !!id,
    refetchInterval: (q) => {
      const s = q.state.data?.job?.status;
      return s === "QUEUED" || s === "RUNNING" ? 1500 : false;
    },
  });
}

export function useClassrooms(includeArchived = false) {
  return useQuery({
    queryKey: ["classrooms", includeArchived],
    queryFn: () => api<ClassroomOut[]>(`/classrooms${qs({ include_archived: includeArchived })}`),
  });
}

export function useAssignments(classroomId: string | undefined) {
  return useQuery({
    queryKey: ["assignments", classroomId],
    queryFn: () => api<AssignmentOut[]>(`/classrooms/${classroomId}/assignments`),
    enabled: !!classroomId,
  });
}

export function useStudents(classroomId: string | undefined) {
  return useQuery({
    queryKey: ["students", classroomId],
    queryFn: () => api<StudentOut[]>(`/classrooms/${classroomId}/students`),
    enabled: !!classroomId,
  });
}

export function useSubmissions(assignmentId: string | undefined) {
  return useQuery({
    queryKey: ["submissions", assignmentId],
    queryFn: () => api<SubmissionOut[]>(`/assignments/${assignmentId}/submissions`),
    enabled: !!assignmentId,
  });
}

export function useRepositories() {
  return useQuery({ queryKey: ["repositories"], queryFn: () => api<RepositoryList>("/repositories") });
}

/** Upload and input limits of this installation (files above max_upload_bytes are refused before upload). */
export function useLimits() {
  return useQuery({ queryKey: ["limits"], queryFn: () => api<LimitsOut>("/system/limits"), staleTime: 10 * 60_000 });
}

/** The server's version (signed-in users only; the public health check exposes no version). */
export function useServerAbout() {
  return useQuery({ queryKey: ["about"], queryFn: () => api<AboutOut>("/system/about"), staleTime: 10 * 60_000 });
}

export function useCapabilities() {
  return useQuery({ queryKey: ["capabilities"], queryFn: () => api<CapabilityOut[]>("/system/capabilities"), staleTime: 60_000 });
}

export function useCoverage() {
  return useQuery({ queryKey: ["coverage"], queryFn: () => api<CoverageStatus>("/similarity/coverage"), staleTime: 60_000 });
}

export function useHealth() {
  return useQuery({ queryKey: ["health"], queryFn: () => api<HealthOut>("/system/health").catch(() => ({ status: "degraded", components: {} }) as HealthOut) });
}

export type OperationsOut = {
  readiness: { ready: boolean; components: Record<string, string> };
  queue: { name: string; depth: number | null };
  workers: { responding: number | null };
  jobs: { running_with_stale_heartbeat: number; queued_older_than_requeue_window: number };
  processing_last_24h: Record<string, { finished: number; failed: number; duration_s_p50: number | null; duration_s_p95: number | null }>;
  storage: { free_bytes: number | null; total_bytes: number | null };
};

export function useOperations(enabled: boolean) {
  return useQuery({ queryKey: ["operations"], queryFn: () => api<OperationsOut>("/system/operations"), enabled });
}

export function useModels() {
  return useQuery({ queryKey: ["models"], queryFn: () => api<ModelOut[]>("/models") });
}

export function useAnalyses(docId: string | undefined) {
  return useQuery({ queryKey: ["analyses", docId], queryFn: () => api<AnalysesOut>(`/documents/${docId}/analyses`), enabled: !!docId });
}

export function useSimilarityRuns(docId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["sim-runs", docId],
    queryFn: () => api<SimilarityRunList>(`/documents/${docId}/similarity`),
    enabled: !!docId && enabled,
    refetchInterval: (q) => (q.state.data?.items.some((r) => r.status === "QUEUED" || r.status === "RUNNING") ? 2000 : false),
  });
}

export function useAiResults(docId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["ai-results", docId],
    queryFn: () => api<AiWritingResultList>(`/documents/${docId}/ai-writing`),
    enabled: !!docId && enabled,
    refetchInterval: (q) => (q.state.data?.items.some((r) => r.status === "queued" || r.status === "running") ? 2000 : false),
  });
}

export function useIntegrity(docId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["integrity", docId],
    queryFn: () => api<IntegrityReport>(`/documents/${docId}/integrity`).catch((e) => {
      if (e?.code === "NO_INSPECTION") return null;
      throw e;
    }),
    enabled: !!docId && enabled,
  });
}

export function useReview(docId: string | undefined) {
  return useQuery({ queryKey: ["review", docId], queryFn: () => api<ReviewOut>(`/documents/${docId}/review`), enabled: !!docId });
}

export { qs };

/** Full layer-B text, fetched in chunks. `offset`/`length` count code points on the server; the
 * chunks are concatenated unchanged, so server offsets index the result (after toUtf16Spans). */
export function useDocText(docId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["doc-text", docId],
    enabled: !!docId && enabled,
    staleTime: Infinity,
    queryFn: async () => {
      const MAX = 3_000_000;
      let offset = 0;
      let text = "";
      let total = 0;
      let sha = "";
      for (;;) {
        const r = await api<{ text: string; length: number; total_chars: number; text_sha256: string; version_id: string }>(
          `/documents/${docId}/text?offset=${offset}&length=200000`,
        );
        text += r.text;
        total = r.total_chars;
        sha = r.text_sha256;
        offset += r.length;
        if (r.length === 0 || offset >= total || offset >= MAX) break;
      }
      return { text, total, truncated: offset < total, sha };
    },
  });
}

export function useBlocks(docId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["blocks", docId],
    enabled: !!docId && enabled,
    staleTime: Infinity,
    queryFn: async () => {
      const items: BlockOut[] = [];
      for (let offset = 0; offset < 20_000; offset += 2000) {
        const r = await api<{ items: BlockOut[]; total: number }>(`/documents/${docId}/blocks?offset=${offset}&limit=2000`);
        items.push(...r.items);
        if (items.length >= r.total || r.items.length === 0) break;
      }
      return items;
    },
  });
}

/** All raw matches of a run (verified evidence, unfiltered), with passages the caller may see. */
export function useSimMatches(runId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["sim-matches", runId],
    enabled: !!runId && enabled,
    staleTime: 60_000,
    queryFn: async () => {
      const items: SimMatch[] = [];
      let total = 0;
      for (let offset = 0; offset < 5000; offset += 500) {
        const r = await api<{ items: SimMatch[]; total: number }>(`/similarity/runs/${runId}/matches?limit=500&offset=${offset}&include_passages=true`);
        items.push(...r.items);
        total = r.total;
        if (items.length >= r.total || r.items.length === 0) break;
      }
      return { items, total };
    },
  });
}

export function useRevisions(runId: string | undefined) {
  return useQuery({
    queryKey: ["sim-revs", runId],
    enabled: !!runId,
    queryFn: () => api<RevisionOut[]>(`/similarity/runs/${runId}/revisions`),
  });
}

/** One AI-writing result with its windows (layer-B offsets). */
export function useAiResult(resultId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["ai-result", resultId],
    enabled: !!resultId && enabled,
    queryFn: () => api<AiWritingResultOut>(`/ai-writing/results/${resultId}`),
  });
}
