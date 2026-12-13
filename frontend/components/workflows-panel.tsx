"use client";

import React, { useEffect, useState, useCallback } from "react";
import {
  Workflow,
  Plus,
  Play,
  Trash2,
  RefreshCw,
  AlertCircle,
  Loader2,
  X,
  Check,
  CheckCircle2,
  XCircle,
} from "lucide-react";
import {
  WorkflowRecord,
  WorkflowStatus,
  WorkflowStepPayload,
  ExecutionRecord,
  AgentRecord,
  listWorkflows,
  createWorkflow,
  deleteWorkflow,
  listAgents,
  runWorkflowExecution,
} from "@/lib/agentops-api";

interface WorkflowsPanelProps {
  searchQuery?: string;
}

export function WorkflowsPanel({ searchQuery = "" }: WorkflowsPanelProps) {
  const [workflows, setWorkflows] = useState<WorkflowRecord[]>([]);
  const [agents, setAgents] = useState<AgentRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Create modal
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [status, setStatus] = useState<WorkflowStatus>("active");
  const [steps, setSteps] = useState<WorkflowStepPayload[]>([
    { stepId: "step-1", name: "Initial Step", description: "", actionType: "llm", order: 1 },
  ]);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  // Run state
  const [runningId, setRunningId] = useState<string | null>(null);
  const [lastExecution, setLastExecution] = useState<ExecutionRecord | null>(null);

  const loadData = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [wfData, agentData] = await Promise.all([
        listWorkflows(),
        listAgents().catch(() => [] as AgentRecord[]),
      ]);
      setWorkflows(wfData);
      setAgents(agentData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load workflows.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const addStep = () => {
    const nextOrder = steps.length + 1;
    setSteps((prev) => [
      ...prev,
      {
        stepId: `step-${nextOrder}`,
        name: `Step ${nextOrder}`,
        description: "",
        actionType: "llm",
        order: nextOrder,
      },
    ]);
  };

  const removeStep = (index: number) => {
    setSteps((prev) =>
      prev
        .filter((_, i) => i !== index)
        .map((s, i) => ({ ...s, order: i + 1 }))
    );
  };

  const updateStepField = (
    index: number,
    field: keyof WorkflowStepPayload,
    value: string | number
  ) => {
    setSteps((prev) =>
      prev.map((s, i) => (i === index ? { ...s, [field]: value } : s))
    );
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (name.trim().length < 2) {
      setFormError("Workflow name must be at least 2 characters.");
      return;
    }
    if (steps.length === 0) {
      setFormError("At least one workflow step is required.");
      return;
    }
    setSubmitting(true);
    try {
      const created = await createWorkflow({
        name: name.trim(),
        description: description.trim() || undefined,
        status,
        steps,
        tags: [],
      });
      setWorkflows((prev) => [created, ...prev]);
      setModalOpen(false);
      setName("");
      setDescription("");
      setSteps([
        { stepId: "step-1", name: "Initial Step", description: "", actionType: "llm", order: 1 },
      ]);
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Failed to create workflow.");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDelete = async (wf: WorkflowRecord) => {
    if (!confirm(`Delete workflow "${wf.name}"?`)) return;
    setError(null);
    try {
      await deleteWorkflow(wf.id);
      setWorkflows((prev) => prev.filter((w) => w.id !== wf.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete workflow.");
    }
  };

  const handleRun = async (wf: WorkflowRecord) => {
    setRunningId(wf.id);
    setError(null);
    try {
      const result = await runWorkflowExecution(wf.id, {});
      setLastExecution(result);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Workflow execution failed.");
    } finally {
      setRunningId(null);
    }
  };

  const filtered = workflows.filter((w) => {
    if (!searchQuery.trim()) return true;
    const q = searchQuery.toLowerCase();
    return (
      w.name.toLowerCase().includes(q) ||
      (w.description || "").toLowerCase().includes(q)
    );
  });

  return (
    <div className="space-y-6">
      <div className="ocean-card rounded-2xl p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
          <div>
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              <Workflow className="w-5 h-5 text-cyan-400" />
              Workflow Orchestration
            </h2>
            <p className="text-xs font-mono text-slate-400 mt-1">
              Build multi-step LangGraph workflows and execute them on demand.
            </p>
          </div>
          <div className="flex items-center gap-2.5">
            <button
              onClick={loadData}
              disabled={loading}
              className="flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#07132c] border border-cyan-500/25 text-xs font-mono text-slate-300 hover:text-cyan-300 disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
              Refresh
            </button>
            <button
              onClick={() => {
                setFormError(null);
                setModalOpen(true);
              }}
              className="flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-gradient-to-r from-cyan-600 to-teal-600 text-white text-xs font-mono font-semibold hover:from-cyan-500 hover:to-teal-500"
            >
              <Plus className="w-3.5 h-3.5" />
              New Workflow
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

      {lastExecution && (
        <div className="ocean-card rounded-2xl p-5 border border-cyan-500/30 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-sm font-bold text-white">
              {lastExecution.status === "completed" ? (
                <CheckCircle2 className="w-4 h-4 text-teal-400" />
              ) : (
                <XCircle className="w-4 h-4 text-rose-400" />
              )}
              <span>Latest Execution: {lastExecution.id}</span>
              <span className="text-xs font-mono px-2 py-0.5 rounded bg-cyan-950 text-cyan-300">
                {lastExecution.status}
              </span>
            </div>
            <button
              onClick={() => setLastExecution(null)}
              className="text-slate-400 hover:text-white"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
          {lastExecution.error && (
            <p className="text-xs font-mono text-rose-300">{lastExecution.error}</p>
          )}
          {lastExecution.stepResults && lastExecution.stepResults.length > 0 && (
            <div className="space-y-2">
              {lastExecution.stepResults.map((step) => (
                <div
                  key={step.stepId}
                  className="p-3 rounded-lg bg-[#040a1a]/80 border border-cyan-950/60 text-xs font-mono flex flex-col sm:flex-row sm:items-center justify-between gap-2"
                >
                  <div>
                    <span className="text-white font-semibold">{step.name}</span>{" "}
                    <span className="text-slate-500">({step.stepId})</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-cyan-300">{step.status}</span>
                    {step.durationMs != null && (
                      <span className="text-slate-400">{step.durationMs}ms</span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {loading ? (
        <div className="ocean-card rounded-2xl p-12 flex flex-col items-center justify-center text-slate-400 font-mono text-xs gap-3">
          <Loader2 className="w-6 h-6 text-cyan-400 animate-spin" />
          <span>Loading workflows...</span>
        </div>
      ) : filtered.length === 0 ? (
        <div className="ocean-card rounded-2xl p-12 text-center space-y-2">
          <Workflow className="w-8 h-8 text-cyan-500/50 mx-auto" />
          <p className="text-sm font-semibold text-slate-200">No workflows found</p>
          <p className="text-xs font-mono text-slate-400">
            Create a workflow to orchestrate agents with LangGraph.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {filtered.map((wf) => (
            <div
              key={wf.id}
              className="ocean-card rounded-xl p-5 border border-cyan-500/15 flex flex-col justify-between gap-4"
            >
              <div className="space-y-2">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-bold text-white">{wf.name}</h3>
                    {wf.description && (
                      <p className="text-xs text-slate-400 mt-0.5">{wf.description}</p>
                    )}
                  </div>
                  <span className="text-[10px] font-mono uppercase px-2 py-0.5 rounded-full bg-cyan-950 text-cyan-300 border border-cyan-700/40">
                    {wf.status}
                  </span>
                </div>
                <div className="text-xs font-mono text-slate-400 pt-1">
                  Steps: {wf.steps?.length || 0}
                </div>
              </div>

              <div className="flex items-center justify-between pt-3 border-t border-cyan-950/50">
                <span className="text-[10px] font-mono text-slate-500 truncate max-w-[160px]">
                  ID: {wf.id}
                </span>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => handleRun(wf)}
                    disabled={runningId === wf.id}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-teal-600/20 border border-teal-500/40 text-teal-300 text-xs font-mono hover:bg-teal-600/30 disabled:opacity-50"
                  >
                    {runningId === wf.id ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Play className="w-3.5 h-3.5" />
                    )}
                    Run
                  </button>
                  <button
                    onClick={() => handleDelete(wf)}
                    className="p-1.5 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-950/40"
                    aria-label={`Delete ${wf.name}`}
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
          <div className="w-full max-w-lg rounded-2xl bg-[#061128] border border-cyan-500/30 p-6 space-y-4 max-h-[90vh] overflow-y-auto">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-white">Create Workflow</h3>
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

            <form onSubmit={handleCreate} className="space-y-3 text-xs font-mono">
              <div>
                <label className="block text-slate-300 mb-1">Workflow Name *</label>
                <input
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Subsea Telemetry Pipeline"
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                  required
                />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Description</label>
                <input
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="Optional description"
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white focus:outline-none focus:border-cyan-400"
                />
              </div>
              <div>
                <label className="block text-slate-300 mb-1">Status</label>
                <select
                  value={status}
                  onChange={(e) => setStatus(e.target.value as WorkflowStatus)}
                  className="w-full px-3 py-2 rounded-lg bg-[#030816] border border-cyan-500/25 text-white"
                >
                  <option value="active">active</option>
                  <option value="draft">draft</option>
                  <option value="paused">paused</option>
                </select>
              </div>

              <div className="space-y-2 pt-2">
                <div className="flex items-center justify-between">
                  <span className="text-slate-300 font-semibold">Steps</span>
                  <button
                    type="button"
                    onClick={addStep}
                    className="text-cyan-400 hover:text-cyan-300 flex items-center gap-1"
                  >
                    <Plus className="w-3.5 h-3.5" /> Add Step
                  </button>
                </div>
                {steps.map((step, idx) => (
                  <div
                    key={idx}
                    className="p-3 rounded-lg bg-[#030816] border border-cyan-950/80 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <input
                        value={step.name}
                        onChange={(e) => updateStepField(idx, "name", e.target.value)}
                        placeholder="Step name"
                        className="flex-1 px-2.5 py-1.5 rounded bg-[#061128] border border-cyan-500/20 text-white"
                        required
                      />
                      {steps.length > 1 && (
                        <button
                          type="button"
                          onClick={() => removeStep(idx)}
                          className="text-rose-400 hover:text-rose-300 p-1"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                    <div className="grid grid-cols-2 gap-2">
                      <input
                        value={step.stepId}
                        onChange={(e) => updateStepField(idx, "stepId", e.target.value)}
                        placeholder="step-id"
                        className="px-2.5 py-1.5 rounded bg-[#061128] border border-cyan-500/20 text-slate-300"
                        required
                      />
                      <select
                        value={step.agentId || ""}
                        onChange={(e) => updateStepField(idx, "agentId", e.target.value)}
                        className="px-2.5 py-1.5 rounded bg-[#061128] border border-cyan-500/20 text-slate-300"
                      >
                        <option value="">No agent assigned</option>
                        {agents.map((a) => (
                          <option key={a.id} value={a.id}>
                            {a.name}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>
                ))}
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
                  Create Workflow
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
