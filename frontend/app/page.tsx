"use client";

import React, { useState, useEffect, useCallback } from "react";
import { Sidebar } from "@/components/sidebar";
import { TopNav } from "@/components/top-nav";
import { MetricCard } from "@/components/metric-card";
import { ExecutionChart } from "@/components/charts/execution-chart";
import { AgentPerformanceChart } from "@/components/charts/agent-performance-chart";
import { ActiveAgents } from "@/components/active-agents";
import { RecentExecutions } from "@/components/recent-executions";
import { SystemHealth } from "@/components/system-health";
import { DemoBadge } from "@/components/demo-badge";
import { MonitoringPanel } from "@/components/monitoring-panel";
import { EvaluationPanel } from "@/components/evaluation-panel";
import { AgentSwarmsPanel } from "@/components/agent-swarms-panel";
import { WorkflowsPanel } from "@/components/workflows-panel";
import { ExecutionTracesPanel } from "@/components/execution-traces-panel";
import {
  OVERVIEW_METRICS,
  EXECUTION_ACTIVITY_DATA,
  AGENT_PERFORMANCE_DATA,
  ACTIVE_AGENTS,
  RECENT_EXECUTIONS,
  SYSTEM_HEALTH_ITEMS,
} from "@/lib/mock-data";
import {
  monitoringApi,
  MonitoringOverview,
} from "@/lib/monitoring-api";
import {
  fetchHealth,
  fetchDatabaseHealth,
  listAgents,
} from "@/lib/agentops-api";
import { MetricCardData } from "@/types/dashboard";
import {
  Compass,
  Sparkles,
  Waves,
  AlertCircle,
  CheckCircle2,
  Sliders,
  Layers,
  ShieldAlert,
  Server,
} from "lucide-react";

export default function DashboardPage() {
  const [activeSection, setActiveSection] = useState<string>("overview");
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState<boolean>(false);
  const [selectedTimeRange, setSelectedTimeRange] = useState<string>("24h");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const [feedbackToast, setFeedbackToast] = useState<string | null>(null);

  // Live backend state
  const [demoMode, setDemoMode] = useState<boolean>(false);
  const [backendConnected, setBackendConnected] = useState<boolean | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [overviewData, setOverviewData] = useState<MonitoringOverview | null>(null);
  const [agentCount, setAgentCount] = useState<number>(0);
  const [dbStatus, setDbStatus] = useState<string>("unknown");

  const showToast = (message: string) => {
    setFeedbackToast(message);
    setTimeout(() => {
      setFeedbackToast(null);
    }, 3500);
  };

  const loadLiveTelemetry = useCallback(async () => {
    setIsRefreshing(true);
    setBackendError(null);
    try {
      const [healthRes, dbRes, monRes, agentsRes] = await Promise.all([
        fetchHealth(),
        fetchDatabaseHealth().catch(() => ({ status: "unknown" })),
        monitoringApi.getOverview().catch(() => null),
        listAgents().catch(() => []),
      ]);
      setBackendConnected(healthRes.status === "ok" || healthRes.status === "healthy");
      setDbStatus(dbRes.status || "unknown");
      setOverviewData(monRes);
      setAgentCount(agentsRes.length);
    } catch (err) {
      setBackendConnected(false);
      setBackendError(
        err instanceof Error ? err.message : "Unable to reach AgentOps backend."
      );
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  useEffect(() => {
    loadLiveTelemetry();
  }, [loadLiveTelemetry]);

  const handleRefresh = () => {
    loadLiveTelemetry();
    showToast("Synchronizing telemetry with AgentOps backend...");
  };

  const liveMetrics: MetricCardData[] = overviewData
    ? [
        {
          id: "total-execs",
          title: "Total Executions",
          value: String(overviewData.totalExecutions),
          change: "Live DB",
          isPositive: true,
          metricLabel: "Executions",
          description: "Recorded workflow executions in MongoDB",
          depthTag: "Live",
          iconName: "Activity",
        },
        {
          id: "success-rate",
          title: "Success Rate",
          value: `${overviewData.successRate.toFixed(1)}%`,
          change: `${overviewData.successfulExecutions} passed`,
          isPositive: overviewData.successRate >= 90,
          metricLabel: "Reliability",
          description: "Completed vs failed workflow executions",
          depthTag: "Live",
          iconName: "ShieldCheck",
        },
        {
          id: "avg-latency",
          title: "Avg Latency",
          value:
            overviewData.avgLatencyMs != null
              ? `${Math.round(overviewData.avgLatencyMs)}ms`
              : "N/A",
          change: "Measured",
          isPositive: true,
          metricLabel: "Latency",
          description: "Average execution duration",
          depthTag: "Live",
          iconName: "Zap",
        },
        {
          id: "active-agents",
          title: "Registered Agents",
          value: String(agentCount),
          change: "MongoDB",
          isPositive: true,
          metricLabel: "Swarm",
          description: "Persisted agents in database",
          depthTag: "Live",
          iconName: "Cpu",
        },
        {
          id: "total-tokens",
          title: "Total Tokens",
          value: overviewData.totalTokens.toLocaleString(),
          change: "LLM Usage",
          isPositive: true,
          metricLabel: "Tokens",
          description: "Recorded prompt + completion tokens",
          depthTag: "Live",
          iconName: "Database",
        },
        {
          id: "est-cost",
          title: "Estimated Cost",
          value:
            overviewData.costAvailable && overviewData.estimatedTotalCostUsd != null
              ? `$${overviewData.estimatedTotalCostUsd.toFixed(4)}`
              : "N/A",
          change: overviewData.costAvailable ? "USD" : "No cost data",
          isPositive: true,
          metricLabel: "Cost",
          description: "Estimated LLM spend",
          depthTag: "Live",
          iconName: "Coins",
        },
      ]
    : [];

  return (
    <div className="min-h-screen bg-[#030712] text-slate-100 flex flex-col">
      {/* Background Deep Ocean Ambient Glows */}
      <div className="fixed inset-0 pointer-events-none z-0 overflow-hidden">
        <div className="absolute -top-40 -left-40 w-[600px] h-[600px] rounded-full bg-cyan-900/10 blur-[130px]" />
        <div className="absolute top-1/3 -right-40 w-[500px] h-[500px] rounded-full bg-teal-900/10 blur-[140px]" />
        <div className="absolute -bottom-40 left-1/3 w-[700px] h-[700px] rounded-full bg-blue-950/20 blur-[150px]" />
      </div>

      {/* Floating Notification Toast */}
      {feedbackToast && (
        <div className="fixed bottom-6 right-6 z-50 flex items-center gap-2.5 px-4 py-3 rounded-xl bg-[#06122d]/95 border border-cyan-400/50 shadow-[0_0_20px_rgba(6,182,212,0.3)] text-xs font-mono text-cyan-200 animate-in fade-in slide-in-from-bottom-4">
          <Sparkles className="w-4 h-4 text-cyan-400" />
          <span>{feedbackToast}</span>
        </div>
      )}

      {/* Sidebar Navigation */}
      <Sidebar
        activeSection={activeSection}
        onSelectSection={(sec) => {
          setActiveSection(sec);
          setMobileSidebarOpen(false);
        }}
        mobileOpen={mobileSidebarOpen}
        onCloseMobile={() => setMobileSidebarOpen(false)}
      />

      {/* Main Layout Area */}
      <div className="flex-1 lg:pl-72 flex flex-col min-w-0 relative z-10">
        {/* Top Navigation Bar */}
        <TopNav
          onOpenMobile={() => setMobileSidebarOpen(true)}
          selectedTimeRange={selectedTimeRange}
          onSelectTimeRange={(range) => {
            setSelectedTimeRange(range);
            showToast(`Time window adjusted to ${range}.`);
          }}
          searchQuery={searchQuery}
          onSearchChange={setSearchQuery}
          onRefresh={handleRefresh}
          isRefreshing={isRefreshing}
          demoMode={demoMode || backendConnected === false}
        />

        {/* Dashboard Content Container */}
        <main className="flex-1 p-4 lg:p-8 space-y-6 max-w-7xl w-full mx-auto">
          {activeSection === "overview" && (
            <>
              {/* Hero Command Banner */}
              <div className="ocean-card rounded-2xl p-6 relative overflow-hidden">
                <div className="relative z-10 flex flex-col md:flex-row md:items-center justify-between gap-4">
                  <div className="space-y-1.5">
                    <div className="flex items-center gap-2.5 flex-wrap">
                      <h1 className="text-xl sm:text-2xl lg:text-3xl font-extrabold text-white tracking-tight">
                        AgentOps
                        <span className="text-cyan-400 font-light ml-2">
                          — Abyssal Intelligence
                        </span>
                      </h1>
                      {demoMode ? (
                        <DemoBadge className="my-0.5" />
                      ) : (
                        <span
                          className={`text-[10px] font-mono uppercase px-2.5 py-0.5 rounded-full border ${
                            backendConnected
                              ? "bg-teal-500/15 text-teal-300 border-teal-500/30"
                              : "bg-rose-500/15 text-rose-300 border-rose-500/30"
                          }`}
                        >
                          {backendConnected ? "Live Backend" : "Backend Offline"}
                        </span>
                      )}
                    </div>
                    <p className="text-xs sm:text-sm text-slate-400 font-mono flex items-center gap-1.5">
                      <Waves className="w-4 h-4 text-cyan-400 shrink-0" />
                      <span>
                        Build. Orchestrate. Observe. Evaluate. Improve. • DB:{" "}
                        <strong className="text-cyan-300">{dbStatus}</strong>
                      </span>
                    </p>
                  </div>

                  <div className="flex items-center gap-2.5 flex-wrap">
                    <button
                      onClick={() => setDemoMode((v) => !v)}
                      className={`px-3.5 py-2 rounded-lg border text-xs font-mono font-medium transition-all ${
                        demoMode
                          ? "bg-amber-500/20 border-amber-400/50 text-amber-200"
                          : "bg-[#07132c] border-cyan-500/25 text-slate-300 hover:text-cyan-300"
                      }`}
                    >
                      {demoMode ? "Exit Demo Mode" : "View Demo Mode"}
                    </button>
                  </div>
                </div>
              </div>

              {backendError && !demoMode && (
                <div className="flex items-center gap-2.5 p-4 rounded-xl bg-rose-950/40 border border-rose-500/40 text-rose-200 text-xs font-mono">
                  <AlertCircle className="w-4 h-4 text-rose-400 shrink-0" />
                  <span>
                    Backend unreachable ({backendError}). Start the FastAPI server or
                    toggle Demo Mode to preview sample telemetry.
                  </span>
                </div>
              )}

              {demoMode ? (
                <>
                  <section aria-label="Demo Key Performance Indicators">
                    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
                      {OVERVIEW_METRICS.map((metric) => (
                        <MetricCard key={metric.id} metric={metric} />
                      ))}
                    </div>
                  </section>

                  <section
                    aria-label="Demo Charts Section"
                    className="grid grid-cols-1 lg:grid-cols-2 gap-6 min-w-0"
                  >
                    <div className="min-w-0">
                      <ExecutionChart data={EXECUTION_ACTIVITY_DATA} />
                    </div>
                    <div className="min-w-0">
                      <AgentPerformanceChart data={AGENT_PERFORMANCE_DATA} />
                    </div>
                  </section>

                  <section aria-label="Demo Active Swarm">
                    <ActiveAgents agents={ACTIVE_AGENTS} searchQuery={searchQuery} />
                  </section>

                  <section aria-label="Demo System Health">
                    <SystemHealth items={SYSTEM_HEALTH_ITEMS} />
                  </section>

                  <section aria-label="Demo Recent Executions">
                    <RecentExecutions
                      traces={RECENT_EXECUTIONS}
                      searchQuery={searchQuery}
                    />
                  </section>
                </>
              ) : (
                <>
                  {liveMetrics.length > 0 ? (
                    <section aria-label="Live Key Performance Indicators">
                      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
                        {liveMetrics.map((metric) => (
                          <MetricCard key={metric.id} metric={metric} />
                        ))}
                      </div>
                    </section>
                  ) : (
                    !backendError && (
                      <div className="ocean-card rounded-2xl p-8 text-center text-xs font-mono text-slate-400">
                        No live execution telemetry yet. Create an agent and run a
                        workflow to populate real metrics.
                      </div>
                    )
                  )}

                  <MonitoringPanel />
                </>
              )}
            </>
          )}

          {activeSection === "swarms" && (
            <AgentSwarmsPanel searchQuery={searchQuery} />
          )}

          {activeSection === "workflows" && (
            <WorkflowsPanel searchQuery={searchQuery} />
          )}

          {activeSection === "traces" && (
            <ExecutionTracesPanel searchQuery={searchQuery} />
          )}

          {activeSection === "sonar" && <MonitoringPanel />}

          {activeSection === "evaluations" && <EvaluationPanel />}

          {(activeSection === "memory" ||
            activeSection === "guardrails" ||
            activeSection === "clusters") && (
            <div className="ocean-card rounded-2xl p-10 text-center space-y-3 border border-cyan-500/20">
              <div className="w-12 h-12 rounded-xl bg-cyan-950/60 border border-cyan-500/30 flex items-center justify-center mx-auto text-cyan-400">
                {activeSection === "memory" && <Layers className="w-6 h-6" />}
                {activeSection === "guardrails" && <ShieldAlert className="w-6 h-6" />}
                {activeSection === "clusters" && <Server className="w-6 h-6" />}
              </div>
              <span className="inline-block text-[10px] font-mono uppercase px-2.5 py-0.5 rounded-full bg-cyan-950 text-cyan-300 border border-cyan-700/40">
                Planned / Future Phase
              </span>
              <h2 className="text-lg font-bold text-white">
                {activeSection === "memory" && "Vector Ocean RAG"}
                {activeSection === "guardrails" && "Trench Guardrails"}
                {activeSection === "clusters" && "Subsea Clusters"}
              </h2>
              <p className="text-xs font-mono text-slate-400 max-w-md mx-auto">
                This module is planned for a future phase and is not yet implemented in
                the backend. Use Agent Swarms, Workflows, Execution Traces, Sonar
                Analytics, and Agent Evaluation for active operations.
              </p>
            </div>
          )}

          {activeSection === "settings" && (
            <div className="ocean-card rounded-2xl p-6 space-y-4">
              <h2 className="text-lg font-bold text-white flex items-center gap-2">
                <Sliders className="w-5 h-5 text-cyan-400" />
                Telemetry &amp; Environment Configuration
              </h2>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs font-mono">
                <div className="p-4 rounded-xl bg-[#040a1a]/80 border border-cyan-950/60 space-y-1.5">
                  <div className="text-slate-400">Backend API Base URL</div>
                  <div className="text-cyan-300 break-all">
                    {process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"}
                  </div>
                </div>
                <div className="p-4 rounded-xl bg-[#040a1a]/80 border border-cyan-950/60 space-y-1.5">
                  <div className="text-slate-400">Connection Status</div>
                  <div className="flex items-center gap-2 text-white">
                    {backendConnected ? (
                      <>
                        <CheckCircle2 className="w-4 h-4 text-teal-400" />
                        <span>Connected (DB: {dbStatus})</span>
                      </>
                    ) : (
                      <>
                        <AlertCircle className="w-4 h-4 text-rose-400" />
                        <span>Disconnected</span>
                      </>
                    )}
                  </div>
                </div>
              </div>
              <p className="text-[11px] font-mono text-slate-500">
                API keys (OpenAI, MongoDB Atlas, JWT secrets) are managed exclusively on
                the backend via environment variables and are never exposed to the
                browser.
              </p>
            </div>
          )}

          {/* Ocean Dashboard Footer */}
          <footer className="pt-8 pb-12 border-t border-cyan-950/60 text-xs font-mono text-slate-500 flex flex-col sm:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-2">
              <Compass className="w-4 h-4 text-cyan-400" />
              <span>
                AgentOps — Abyssal Intelligence v1.0.0 • AI Agent Production Control Plane
              </span>
            </div>
            <div className="flex items-center gap-4 text-[11px]">
              <span className="text-teal-400/80">
                Backend: {backendConnected ? "Online" : "Offline"}
              </span>
              <span className="text-slate-400">
                {demoMode ? "Demo Mode Active" : "Live Telemetry"}
              </span>
            </div>
          </footer>
        </main>
      </div>
    </div>
  );
}
