"use client";

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "./api";
import type { Me } from "./types";

/** Loads the current user; redirects to /login when the session is missing or expired. */
export function useSession() {
  const router = useRouter();
  const [me, setMe] = useState<Me | null>(null);
  const [error, setError] = useState<ApiError | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<Me>("/me")
      .then((m) => !cancelled && setMe(m))
      .catch((e: ApiError) => {
        if (cancelled) return;
        if (e.status === 401) router.replace("/login");
        else setError(e);
      });
    return () => {
      cancelled = true;
    };
  }, [router]);

  const logout = useCallback(async () => {
    try {
      await api("/auth/logout", { method: "POST" });
    } finally {
      router.replace("/login");
    }
  }, [router]);

  return { me, error, logout };
}

/** Redirect to the login page on 401 from any later request. */
export function useAuthErrorHandler() {
  const router = useRouter();
  return useCallback(
    (e: unknown) => {
      if (e instanceof ApiError && e.status === 401) router.replace("/login");
    },
    [router],
  );
}
