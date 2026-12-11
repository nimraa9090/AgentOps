"use client";

import React, { useEffect, useState, useCallback } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Coins,
  Cpu,
  RefreshCw,
  Terminal,
  XCircle,
} from "lucide-react";
import {
  ResponsiveContainer,
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
} from "recharts";
import {
  monitoringApi,
  MonitoringOverview,
  ExecutionMetricItem,
  LatencyStats,
  FailureStats,
  ExecutionLogItem,
  TokenUsageStats,
} from "@/lib/monitoring-api";

export function MonitoringPanel() {
  const [overview, setOverview] = useState<MonitoringOverview | null>(null);
  const [executions, setExecutions] = useState<ExecutionMetricItem[]>([]);
  const [latency, setLatency] = useState<LatencyStats | null>(null);
  const [failures, setFailures] = useState<FailureStats | null>(null);
  const [logs, setLogs] = useState<ExecutionLogItem[]>([]);
  const [usage, setUsage] = useState<TokenUsageStats | null>(null);

  const [logLevel, setLogLevel] = useState<string>("");
  const [logExecFilter, setLogExecFilter] = useState<string>("");
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, ex, lat, fail, lg, usg] = await Promise.all([
        monitoringApi.getOverview(),
        monitoringApi.getExecutions(10),
        monitoringApi.getLatency(20),
        monitoringApi.getFailures(),
        monitoringApi.getLogs({
          level: logLevel || undefined,
          executionId: logExecFilter || undefined,
          limit: 25,
        }),
        monitoringApi.getUsage(),
      ]);
      setOverview(ov);
      setExecutions(ex.items);
      setLatency(lat);
      setFailures(fail);
      setLogs(lg.items);
      setUsage(usg);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to connect to AgentOps monitoring backend."
      );
    } finally {
      setLoading(false);
    }
  }, [logLevel, logExecFilter]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const formatMs = (ms: number | null) =>
    ms === null || ms === undefined ? "—" : `${ms.toFixed(0)} ms`;

  return (
    <section className="space-y-6 mt-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-cyan-100 flex items-center gap-2">
            <Activity className="w-5 h-5 text-cyan-400" />
            Live Production Observability
          </h2>
          <p className="text-xs text-slate-400">
            Real-time execution telemetry, latency trends, failure diagnostics, and LLM usage
          </p>
        </div>
        <button
          onClick={() => void loadAll()}
          disabled={loading}
          className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg bg-cyan-950/60 border border-cyan-500/30 text-xs font-mono text-cyan-200 hover:bg-cyan-900/50 transition disabled:opacity-50"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          Sync Telemetry
        </button>
      </div>

      {error && (
        <div className="p-4 rounded-xl bg-rose-950/40 border border-rose-500/40 text-xs text-rose-200 flex items-center gap-2">
          <XCircle className="w-4 h-4 text-rose-400 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Overview Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="p-4 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <div className="text-xs text-slate-400 flex items-center justify-between">
            <span>Total Executions</span>
            <CheckCircle2 className="w-4 h-4 text-cyan-400" />
          </div>
          <div className="text-2xl font-bold text-slate-100 mt-1">
            {overview ? overview.totalExecutions : "—"}
          </div>
          <div className="text-[11px] text-cyan-300/80 mt-1">
            {overview ? `${overview.successRate}% success rate` : "Awaiting data"}
          </div>
        </div>

        <div className="p-4 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <div className="text-xs text-slate-400 flex items-center justify-between">
            <span>Avg Latency</span>
            <Clock className="w-4 h-4 text-teal-400" />
          </div>
          <div className="text-2xl font-bold text-slate-100 mt-1">
            {overview ? formatMs(overview.avgLatencyMs) : "—"}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            {latency ? `${latency.sampleCount} samples` : "No samples"}
          </div>
        </div>

        <div className="p-4 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <div className="text-xs text-slate-400 flex items-center justify-between">
            <span>Failed Executions</span>
            <AlertTriangle className="w-4 h-4 text-rose-400" />
          </div>
          <div className="text-2xl font-bold text-slate-100 mt-1">
            {overview ? overview.failedExecutions : "—"}
          </div>
          <div className="text-[11px] text-rose-300/80 mt-1">
            {failures ? `${failures.totalRetries} total retries` : "No failures"}
          </div>
        </div>

        <div className="p-4 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <div className="text-xs text-slate-400 flex items-center justify-between">
            <span>LLM Tokens & Est. Cost</span>
            <Coins className="w-4 h-4 text-amber-400" />
          </div>
          <div className="text-2xl font-bold text-slate-100 mt-1">
            {overview ? overview.totalTokens.toLocaleString() : "—"}
          </div>
          <div className="text-[11px] text-slate-400 mt-1">
            {overview?.costAvailable && overview.estimatedTotalCostUsd !== null
              ? `Est. $${overview.estimatedTotalCostUsd.toFixed(5)} USD`
              : "Pricing unavailable"}
          </div>
        </div>
      </div>

      {/* Latency Trend Chart & LLM Usage */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 p-5 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <h3 className="text-sm font-semibold text-cyan-100 mb-3">
            Execution Latency Trend (ms)
          </h3>
          {latency && latency.recentTrends.length > 0 ? (
            <div className="h-56 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={latency.recentTrends}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#0f2942" />
                  <XAxis
                    dataKey="executionId"
                    tickFormatter={(v: string) => v.slice(-6)}
                    stroke="#64748b"
                    fontSize={11}
                  />
                  <YAxis stroke="#64748b" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#040816",
                      borderColor: "#0e7490",
                      fontSize: "12px",
                    }}
                  />
                  <Area
                    type="monotone"
                    dataKey="durationMs"
                    stroke="#06b6d4"
                    fill="#0891b2"
                    fillOpacity={0.25}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <div className="h-56 flex items-center justify-center text-xs text-slate-500">
              No completed execution latency samples recorded yet.
            </div>
          )}
        </div>

        <div className="p-5 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <h3 className="text-sm font-semibold text-cyan-100 mb-3 flex items-center gap-2">
            <Cpu className="w-4 h-4 text-cyan-400" />
            LLM Model Usage
          </h3>
          {usage && usage.breakdown.length > 0 ? (
            <div className="space-y-3">
              {usage.breakdown.map((b) => (
                <div
                  key={`${b.provider}-${b.model}`}
                  className="p-3 rounded-lg bg-[#040816]/70 border border-cyan-950/60 text-xs"
                >
                  <div className="flex justify-between font-medium text-cyan-200">
                    <span>{b.model}</span>
                    <span className="text-slate-400">{b.provider}</span>
                  </div>
                  <div className="flex justify-between text-slate-400 mt-1">
                    <span>{b.totalTokens.toLocaleString()} tokens</span>
                    <span>
                      {b.estimatedCostUsd !== null
                        ? `Est. $${b.estimatedCostUsd.toFixed(5)}`
                        : "No pricing"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="h-48 flex items-center justify-center text-xs text-slate-500">
              No LLM token usage recorded yet.
            </div>
          )}
        </div>
      </div>

      {/* Recent Executions & Structured Logs */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="p-5 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <h3 className="text-sm font-semibold text-cyan-100 mb-3">
            Recent Execution Activity
          </h3>
          {executions.length > 0 ? (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
              {executions.map((ex) => (
                <div
                  key={ex.executionId}
                  className="p-3 rounded-lg bg-[#040816]/70 border border-cyan-950/60 text-xs flex items-center justify-between gap-2"
                >
                  <div className="min-w-0">
                    <div className="font-mono text-cyan-200 truncate">
                      {ex.executionId}
                    </div>
                    <div className="text-slate-400 truncate">
                      Workflow: {ex.workflowId} • {ex.completedSteps}/{ex.totalSteps} steps
                    </div>
                  </div>
                  <div className="text-right shrink-0">
                    <span
                      className={`px-2 py-0.5 rounded text-[10px] font-mono uppercase ${
                        ex.status === "completed"
                          ? "bg-emerald-950/70 text-emerald-300 border border-emerald-500/30"
                          : ex.status === "failed"
                          ? "bg-rose-950/70 text-rose-300 border border-rose-500/30"
                          : "bg-cyan-950/70 text-cyan-300 border border-cyan-500/30"
                      }`}
                    >
                      {ex.status}
                    </span>
                    <div className="text-slate-400 mt-1">{formatMs(ex.durationMs)}</div>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="h-48 flex items-center justify-center text-xs text-slate-500">
              No executions recorded yet.
            </div>
          )}
        </div>

        <div className="p-5 rounded-xl bg-[#061024]/80 border border-cyan-900/40 backdrop-blur-md">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <h3 className="text-sm font-semibold text-cyan-100 flex items-center gap-2">
              <Terminal className="w-4 h-4 text-cyan-400" />
              Structured Execution Logs
            </h3>
            <div className="flex items-center gap-2">
              <input
                type="text"
                value={logExecFilter}
                onChange={(e) => setLogExecFilter(e.target.value)}
                placeholder="Execution ID..."
                className="px-2 py-1 rounded bg-[#040816] border border-cyan-900/50 text-xs text-slate-200 w-28"
              />
              <select
                value={logLevel}
                onChange={(e) => setLogLevel(e.target.value)}
                className="px-2 py-1 rounded bg-[#040816] border border-cyan-900/50 text-xs text-slate-200"
              >
                <option value="">All Levels</option>
                <option value="INFO">INFO</option>
                <option value="WARNING">WARNING</option>
                <option value="ERROR">ERROR</option>
              </select>
            </div>
          </div>

          {logs.length > 0 ? (
            <div className="space-y-2 max-h-72 overflow-y-auto pr-1 font-mono text-[11px]">
              {logs.map((log) => (
                <div
                  key={log.id}
                  className="p-2.5 rounded bg-[#040816]/80 border border-cyan-950/60"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={
                        log.level === "ERROR"
                          ? "text-rose-400 font-semibold"
                          : log.level === "WARNING"
                          ? "text-amber-400 font-semibold"
                          : "text-cyan-400 font-semibold"
                      }
                    >
                      [{log.level}] {log.event}
                    </span>
                    <span className="text-slate-500">
                      {new Date(log.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                  <div className="text-slate-300 mt-1">{log.message}</div>
                  {log.errorDetails && (
                    <div className="text-rose-300/90 mt-1 break-all">
                      {log.errorDetails}
                    </div>
                  )}
                </div>
              ))}
            </div>
          ) : (
            <div className="h-48 flex items-center justify-center text-xs text-slate-500">
              No execution logs match the current filter.
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
