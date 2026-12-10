"use client";

import { Component } from "react";

/** Catches rendering errors in one region so the rest of the page keeps working. Shows no stack
 * trace; the error is logged to the browser console for developers only. */
export class ErrorBoundary extends Component<{ fallback: React.ReactNode; children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: unknown) {
    console.error("render error", error instanceof Error ? error.name : "unknown");
  }
  render() {
    return this.state.failed ? this.props.fallback : this.props.children;
  }
}
