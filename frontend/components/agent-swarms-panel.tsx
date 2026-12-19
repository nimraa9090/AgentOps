"use client";

import React, { useEffect, useState, useCallback } from "react";
import {
  Bot,
  Plus,
  Pencil,
  Trash2,
  RefreshCw,
  AlertCircle,
  Loader2,
  X,
  Check,
  Cpu,
  Anchor,
} from "lucide-react";
import {
  AgentRecord,
  AgentStatus,
  LLMProviderInfo,
  listAgents,
  createAgent,
  updateAgent,
  deleteAgent,
  fetchLLMProviders,
  fetchLLMModels,
} from "@/lib/agentops-api";

interface AgentSwarmsPanelProps {
  searchQuery?: string;
}

const STATUS_BADGE: Record<AgentStatus, string> = {
  active: "bg-teal-500/15 text-teal-300 border-teal-500/30",
  computing: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  idle: "bg-slate-500/15 text-slate-300 border-slate-500/30",
  degraded: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

export function AgentSwarmsPanel({ searchQuery = "" }: AgentSwarmsPanelProps) {
  const [agents, setAgents] = useState<AgentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [editingAgent, setEditingAgent] = useState<AgentRecord | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Form fields
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [provider, setProvider] = useState("gemini");
  const [model, setModel] = useState("gemini-2.5-flash");
  const [providers, setProviders] = useState<LLMProviderInfo[]>([]);
  const [availableModels, setAvailableModels] = useState<string[]>([]);
  const [loadingModels, setLoadingModels] = useState(false);
  const [status, setStatus] = useState<AgentStatus>("idle");
  const [currentTask, setCurrentTask] = useState("Standby");
  const [depthMeters, setDepthMeters] = useState<number>(200);

  const loadAgents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listAgents();
      setAgents(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAgents();
    fetchLLMProviders()
      .then((res) => {
        setProviders(res.providers || []);
        if (res.defaultProvider) {
          setProvider(res.defaultProvider);
        }
      })
      .catch(() => {});
  }, [loadAgents]);

  useEffect(() => {
    if (!modalOpen || !provider) return;
    let cancelled = false;
    setLoadingModels(true);
    fetchLLMModels(provider)
      .then((res) => {
        if (cancelled) return;
        const models = res.models || [];
        setAvailableModels(models);
        if (models.length > 0 && !models.includes(model) && !editingAgent) {
          setModel(models[0]);
        }
      })
      .catch(() => {
        if (!cancelled) setAvailableModels([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingModels(false);
      });
    return () => {
      cancelled = true;
    };
  }, [modalOpen, provider, editingAgent]);

  const openCreateModal = () => {
    setEditingAgent(null);
    setName("");
    setRole("");
    const defaultProv = providers.find((p) => p.configured)?.id || provider || "gemini";
    setProvider(defaultProv);
    const provInfo = providers.find((p) => p.id === defaultProv);
    setModel(provInfo?.defaultModel || "gemini-2.5-flash");
    setStatus("idle");
    setCurrentTask("Standby");
    setDepthMeters(200);
    setFormError(null);
    setModalOpen(true);
  };

  const openEditModal = (agent: AgentRecord) => {
    setEditingAgent(agent);
    setName(agent.name);
    setRole(agent.role);
    setProvider(agent.provider || (agent.model.startsWith("gemini-") ? "gemini" : "freeai"));
    setModel(agent.model);
    setStatus(agent.status);
    setCurrentTask(agent.currentTask || "Standby");
    setDepthMeters(agent.operationalDepthMeters ?? 200);
    setFormError(null);
    setModalOpen(true);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (name.trim().length < 2 || role.trim().length < 2 || model.trim().length < 2) {
      setFormError("Name, role, and model must each be at least 2 characters.");
      return;
    }

    setSubmitting(true);
    try {
      if (editingAgent) {
        const updated = await updateAgent(editingAgent.id, {
          name: name.trim(),
          role: role.trim(),
          provider: provider.trim() || null,
          model: model.trim(),
          status,
          currentTask: currentTask.trim() || "Standby",
          operationalDepthMeters: Number(depthMeters) || 0,
        });
        setAgents((prev) => prev.map((a) => (a.id === updated.id ? updated : a)));
      } else {
        const created = await createAgent({
          name: name.trim(),
          role: role.trim(),
          provider: provider.trim() || null,
          model: model.trim(),
          status,
          currentTask: currentTask.trim() || "Standby",
          operationalDepthMeters: Number(depthMeters) || 0,
        });
        setAgents((prev) => [created, ...prev]);
      }
      setModalOpen(false);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to save agent.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (agent: AgentRecord) => {
    if (!confirm(`Delete agent "${agent.name}"?`)) return;
    setError(null);
    try {
      await deleteAgent(agent.id);
      setAgents((prev) => prev.filter((a) => a.id !== agent.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete agent.");
    }
  };

  const filtered = agents.filter((a) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      a.name.toLowerCase().includes(q) ||
      a.role.toLowerCase().includes(q) ||
      a.model.toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="ocean-card rounded-2xl p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <Bot className="w-5 h-5 text-cyan-400" />
              Agent Swarms Management
            </h2>
            <p className="text-xs font-mono text-slate-400 mt-1">
              Create, configure, and monitor persistent AI agents in MongoDB.
            </p>
          </div>
          <div className="flex items-center gap-2.5">
            <button
              onClick={loadAgents}
              disabled={loading}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#07132c] border border-cyan-500/25 text-xs font-mono text-slate-300 hover:text-cyan-300 transition-colors disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              onClick={openCreateModal}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-gradient-to-r from-cyan-600 to-teal-600 text-white text-xs font-mono font-semibold hover:from-cyan-500 hover:to-teal-500 transition-all"
            >
              <Plus className="w-3.5 h-3.5" />
              New Agent
            </button>
          </div>
        </div>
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
          <span>Loading agents from backend...</span>
        </div>
      ) : filtered.length === 0 ? (
        <div className="ocean-card rounded-2xl p-12 text-center space-y-3">
          <Bot className="w-8 h-8 text-cyan-500/50 mx-auto" />
          <p className="text-sm font-semibold text-slate-200">
            {agents.length === 0 ? "No agents registered yet" : "No agents match your search"}
          </p>
          <p className="text-xs font-mono text-slate-400">
            {agents.length === 0
              ? "Create your first agent to start orchestrating workflows."
              : "Try clearing or adjusting your search query."}
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {filtered.map((agent) => (
            <div
              key={agent.id}
              className="ocean-card rounded-xl p-5 flex flex-col justify-between gap-4 border border-cyan-500/15 hover:border-cyan-400/35 transition-colors"
            >
              <div className="space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-white">{agent.name}</h3>
                    <p className="text-xs text-slate-400 mt-0.5">{agent.role}</p>
                  </div>
                  <span
                    className={`text-[10px] font-mono uppercase px-2 py-0.5 rounded-full border ${
                      STATUS_BADGE[agent.status] || STATUS_BADGE.idle
                    }`}
                  >
                    {agent.status}
                  </span>
                </div>

                <div className="space-y-1.5 text-xs font-mono text-slate-400 bg-[#040a1a]/70 p-3 rounded-lg border border-cyan-950/60">
                  <div className="flex items-center gap-2 text-cyan-300">
                    <Cpu className="w-3.5 h-3.5 shrink-0" />
                    <span className="truncate">{agent.model}</span>
                  </div>
                  <div className="flex items-center gap-2">
                    <Anchor className="w-3.5 h-3.5 text-teal-400 shrink-0" />
                    <span>{agent.codenamedDepth || `${agent.operationalDepthMeters}m`}</span>
                  </div>
                  <p className="text-[11px] text-slate-400 line-clamp-2 pt-1">
                    Task: {agent.currentTask || "Standby"}
                  </p>
                </div>
              </div>

              <div className="flex items-center justify-between pt-2 border-t border-cyan-950/50">
                <span className="text-[10px] font-mono text-slate-500 truncate max-w-[140px]">
                  ID: {agent.id}
                </span>
                <div className="flex items-center gap-1.5">
                  <button
                    onClick={() => openEditModal(agent)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-cyan-300 hover:bg-cyan-950/40 transition-colors"
                    aria-label={`Edit ${agent.name}`}
                  >
                    <Pencil className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={() => handleDelete(agent)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-950/40 transition-colors"
                    aria-label={`Delete ${agent.name}`}
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {modalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 backdrop-blur-sm p-4">
          <div className="w-full max-w-md rounded-2xl bg-[#061128] border border-cyan-500/30 p-6 space-y-4 shadow-2xl">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">
                {editingAgent ? "Edit Agent" : "Create New Agent"}
              </h3>
              <button
                onClick={() => setModalOpen(false)}
                className="p-1 rounded-lg text-slate-400 hover:text-white"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {formError && (
              <div className="p-3 rounded-lg bg-rose-950/50 border border-rose-500/40 text-rose-200 text-xs font-mono">
                {formError}
              </div>
            )}

            <form onSubmit={handleSubmit} className="space-y-3 text-xs font-mono">
              <div>
                <label className="block text-slate-300 mb-1">Agent Name *</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Kraken-Router v2.4"
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                  required
                />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Role *</label>
                <input
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  placeholder="e.g. Central Orchestrator"
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                  required
                />
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Provider *</label>
                  <select
                    value={provider}
                    onChange={(e) => {
                      const next = e.target.value;
                      setProvider(next);
                      const info = providers.find((p) => p.id === next);
                      if (info?.defaultModel) {
                        setModel(info.defaultModel);
                      }
                    }}
                    className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                  >
                    {(providers.length > 0
                      ? providers
                      : [
                          { id: "gemini", name: "Gemini", configured: true, defaultModel: "gemini-2.5-flash" },
                          { id: "freeai", name: "FreeAI", configured: true, defaultModel: "auto/coding:free" },
                          { id: "openai", name: "OpenAI", configured: false, defaultModel: "gpt-4o-mini" },
                        ]
                    ).map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}{p.configured ? "" : " (unconfigured)"}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="block text-slate-300 mb-1">
                    Model * {loadingModels ? <span className="text-xs text-cyan-400">(loading...)</span> : null}
                  </label>
                  {availableModels.length > 0 ? (
                    <select
                      value={availableModels.includes(model) ? model : "__manual__"}
                      onChange={(e) => {
                        if (e.target.value !== "__manual__") {
                          setModel(e.target.value);
                        }
                      }}
                      className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400 mb-1.5"
                    >
                      {availableModels.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                      <option value="__manual__">Manual / Custom...</option>
                    </select>
                  ) : null}
                  <input
                    value={model}
                    onChange={(e) => setModel(e.target.value)}
                    placeholder={provider === "freeai" ? "auto/coding:free" : "gemini-2.5-flash"}
                    className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                    required
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-slate-300 mb-1">Status</label>
                  <select
                    value={status}
                    onChange={(e) => setStatus(e.target.value as AgentStatus)}
                    className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                  >
                    <option value="idle">idle</option>
                    <option value="active">active</option>
                    <option value="computing">computing</option>
                    <option value="degraded">degraded</option>
                  </select>
                </div>
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Current Task</label>
                <input
                  value={currentTask}
                  onChange={(e) => setCurrentTask(e.target.value)}
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">
                  Operational Depth (0 - 11500m)
                </label>
                <input
                  type="number"
                  min={0}
                  max={11500}
                  value={depthMeters}
                  onChange={(e) => setDepthMeters(Number(e.target.value))}
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                />
              </div>

              <div className="flex justify-end gap-2 pt-3">
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  className="px-3.5 py-2 rounded-lg bg-slate-800 text-slate-300 hover:text-white"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="flex items-center gap-1.5 px-4 py-2 rounded-lg bg-gradient-to-r from-cyan-600 to-teal-600 text-white font-semibold disabled:opacity-50"
                >
                  {submitting ? (
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  ) : (
                    <Check className="w-3.5 h-3.5" />
                  )}
                  {editingAgent ? "Save Changes" : "Create Agent"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
