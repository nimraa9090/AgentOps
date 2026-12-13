"use client";

import React, { useEffect, useState, useCallback } from "react";
import {
  Route,
  RefreshCw,
  AlertCircle,
  Loader2,
  ChevronDown,
  ChevronRight,
  Clock,
  Coins,
  Cpu,
} from "lucide-react";
import {
  ExecutionMetricItem,
  monitoringApi,
} from "@/lib/monitoring-api";

interface StepMetricItem {
  stepId: string;
  name: string;
  status: string;
  durationMs?: number | null;
  totalTokens: number;
  retryCount: number;
  error?: string | null;
}

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1";

interface ExecutionTracesPanelProps {
  searchQuery?: string;
}

export function ExecutionTracesPanel({ searchQuery = "" }: ExecutionTracesPanelProps) {
  const [executions, setExecutions] = useState<ExecutionMetricItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [stepsByExec, setStepsByExec] = useState<Record<string, StepMetricItem[]>>({});
  const [loadingStepsId, setLoadingStepsId] = useState<string | null>(null);

  const loadExecutions = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await monitoringApi.getExecutions(50);
      setExecutions(res.items || []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load execution traces.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadExecutions();
  }, [loadExecutions]);

  const toggleExpand = async (executionId: string) => {
    if (expandedId === executionId) {
      setExpandedId(null);
      return;
    }
    setExpandedId(executionId);
    if (!stepsByExec[executionId]) {
      setLoadingStepsId(executionId);
      try {
        const res = await fetch(
          `${API_BASE}/monitoring/executions/${encodeURIComponent(executionId)}/steps`,
          { cache: "no-store" }
        );
        const steps: StepMetricItem[] = res.ok ? await res.json() : [];
        setStepsByExec((prev) => ({ ...prev, [executionId]: steps }));
      } catch {
        setStepsByExec((prev) => ({ ...prev, [executionId]: [] }));
      } finally {
        setLoadingStepsId(null);
      }
    }
  };

  const filtered = executions.filter((ex) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      ex.executionId.toLowerCase().includes(q) ||
      ex.workflowId.toLowerCase().includes(q) ||
      ex.status.toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="ocean-card rounded-2xl p-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <Route className="w-5 h-5 text-cyan-400" />
            Execution Traces
          </h2>
          <p className="text-xs font-mono text-slate-400 mt-1">
            Inspect workflow execution IDs, step-level latency, retries, tokens, and errors.
          </p>
        </div>
        <button
          onClick={loadExecutions}
          disabled={loading}
          className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#07132c] border border-cyan-500/25 text-xs font-mono text-slate-300 hover:text-cyan-300 disabled:opacity-50 self-start sm:self-auto"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="flex items-center gap-2.5 p-4 rounded-xl bg-rose-950/40 border border-rose-500/40 text-rose-200 text-xs font-mono">
          <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {loading ? (
        <div className="ocean-card rounded-2xl p-12 flex flex-col items-center justify-center text-slate-400 font-mono text-xs gap-3">
          <Loader2 className="w-6 h-6 text-cyan-400 animate-spin" />
          <span>Loading execution traces...</span>
        </div>
      ) : filtered.length === 0 ? (
        <div className="ocean-card rounded-2xl p-12 text-center space-y-2">
          <Route className="w-8 h-8 text-cyan-500/50 mx-auto" />
          <p className="text-sm font-semibold text-slate-200">No execution traces recorded</p>
          <p className="text-xs font-mono text-slate-400">
            Run a workflow from the Workflows tab to generate real execution traces.
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {filtered.map((ex) => {
            const isExpanded = expandedId === ex.executionId;
            const steps = stepsByExec[ex.executionId] || [];
            return (
              <div
                key={ex.executionId}
                className="ocean-card rounded-xl border border-cyan-500/15 overflow-hidden"
              >
                <button
                  onClick={() => toggleExpand(ex.executionId)}
                  className="w-full p-4 flex flex-col md:flex-row md:items-center justify-between gap-3 text-left hover:bg-cyan-950/20 transition-colors"
                >
                  <div className="flex items-center gap-3 min-w-0">
                    {isExpanded ? (
                      <ChevronDown className="w-4 h-4 text-cyan-400 shrink-0" />
                    ) : (
                      <ChevronRight className="w-4 h-4 text-slate-400 shrink-0" />
                    )}
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 flex-wrap">
                        <span className="text-xs font-mono font-bold text-white truncate">
                          {ex.executionId}
                        </span>
                        <span
                          className={`text-[10px] font-mono uppercase px-2 py-0.5 rounded-full border ${
                            ex.status === "completed"
                              ? "bg-teal-500/15 text-teal-300 border-teal-500/30"
                              : ex.status === "failed"
                              ? "bg-rose-500/15 text-rose-300 border-rose-500/30"
                              : "bg-cyan-500/15 text-cyan-300 border-cyan-500/30"
                          }`}
                        >
                          {ex.status}
                        </span>
                      </div>
                      <p className="text-[11px] font-mono text-slate-400 mt-0.5 truncate">
                        Workflow: {ex.workflowId}
                      </p>
                    </div>
                  </div>

                  <div className="flex items-center gap-4 text-xs font-mono text-slate-400 flex-wrap">
                    <span className="flex items-center gap-1">
                      <Clock className="w-3.5 h-3.5 text-cyan-400" />
                      {ex.durationMs != null ? `${ex.durationMs}ms` : "—"}
                    </span>
                    <span className="flex items-center gap-1">
                      <Cpu className="w-3.5 h-3.5 text-teal-400" />
                      {ex.totalTokens} tok
                    </span>
                    <span className="flex items-center gap-1">
                      <Coins className="w-3.5 h-3.5 text-amber-400" />
                      {ex.estimatedCostUsd != null
                        ? `$${ex.estimatedCostUsd.toFixed(4)}`
                        : "N/A"}
                    </span>
                    <span>
                      Steps: {ex.completedSteps}/{ex.totalSteps}
                    </span>
                  </div>
                </button>

                {isExpanded && (
                  <div className="px-4 pb-4 pt-2 border-t border-cyan-950/60 bg-[#030816]/60 space-y-3">
                    {ex.error && (
                      <div className="p-3 rounded-lg bg-rose-950/40 border border-rose-500/30 text-xs font-mono text-rose-200">
                        Error: {ex.error}
                      </div>
                    )}
                    <div className="text-[11px] font-mono text-slate-400 flex flex-wrap gap-4">
                      <span>Started: {ex.startedAt || "—"}</span>
                      <span>Completed: {ex.completedAt || "—"}</span>
                      <span>Retries: {ex.retryCount}</span>
                    </div>

                    {loadingStepsId === ex.executionId ? (
                      <div className="flex items-center gap-2 text-xs font-mono text-slate-400 py-2">
                        <Loader2 className="w-3.5 h-3.5 animate-spin text-cyan-400" />
                        Loading step metrics...
                      </div>
                    ) : steps.length === 0 ? (
                      <p className="text-xs font-mono text-slate-500">
                        No step-level metrics recorded for this execution.
                      </p>
                    ) : (
                      <div className="space-y-2">
                        {steps.map((s) => (
                          <div
                            key={s.stepId}
                            className="p-3 rounded-lg bg-[#061128]/70 border border-cyan-900/40 text-xs font-mono flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                          >
                            <div>
                              <span className="text-white font-semibold">{s.name}</span>{" "}
                              <span className="text-slate-500">({s.stepId})</span>
                              {s.error && (
                                <p className="text-rose-300 text-[11px] mt-1">{s.error}</p>
                              )}
                            </div>
                            <div className="flex items-center gap-3 text-[11px] text-slate-300">
                              <span>{s.status}</span>
                              <span>{s.durationMs != null ? `${s.durationMs}ms` : "—"}</span>
                              <span>{s.totalTokens} tok</span>
                              <span>retries: {s.retryCount}</span>
                            </div>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
