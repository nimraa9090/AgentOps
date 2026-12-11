"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  listDatasets,
  createDataset,
  updateDataset,
  deleteDataset,
  startEvaluation,
  listEvaluations,
  getEvaluationResults,
  getEvaluationMetrics,
  listWorkflowOptions,
  listAgentOptions,
  type EvaluationDataset,
  type EvaluationRun,
  type EvaluationCaseResult,
  type EvaluationMetrics,
  type ScoringMethod,
  type TestCaseCreate,
  type WorkflowOption,
  type AgentOption,
} from "@/lib/evaluation-api";

export function EvaluationPanel() {
  const [datasets, setDatasets] = useState<EvaluationDataset[]>([]);
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [metrics, setMetrics] = useState<EvaluationMetrics | null>(null);
  const [workflows, setWorkflows] = useState<WorkflowOption[]>([]);
  const [agents, setAgents] = useState<AgentOption[]>([]);

  const [selectedRun, setSelectedRun] = useState<EvaluationRun | null>(null);
  const [caseResults, setCaseResults] = useState<EvaluationCaseResult[]>([]);
  const [loading, setLoading] = useState(true);
  const [runningEval, setRunningEval] = useState(false);
  const [loadingResults, setLoadingResults] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Run configuration state
  const [selectedDatasetId, setSelectedDatasetId] = useState("");
  const [targetType, setTargetType] = useState<"workflow" | "agent">("workflow");
  const [selectedTargetId, setSelectedTargetId] = useState("");
  const [scoringMethod, setScoringMethod] = useState<ScoringMethod>("hybrid");
  const [passThreshold, setPassThreshold] = useState(70);
  const [useLlmJudge, setUseLlmJudge] = useState(true);

  // Dataset editor modal/panel state
  const [showDatasetForm, setShowDatasetForm] = useState(false);
  const [editingDatasetId, setEditingDatasetId] = useState<string | null>(null);
  const [dsName, setDsName] = useState("");
  const [dsDesc, setDsDesc] = useState("");
  const [dsCases, setDsCases] = useState<TestCaseCreate[]>([
    { input: "", expected_output: "", criteria: "" },
  ]);
  const [savingDataset, setSavingDataset] = useState(false);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ds, evalRuns, evalMetrics, wfList, agList] = await Promise.all([
        listDatasets(),
        listEvaluations(),
        getEvaluationMetrics(),
        listWorkflowOptions(),
        listAgentOptions(),
      ]);
      setDatasets(ds);
      setRuns(evalRuns);
      setMetrics(evalMetrics);
      setWorkflows(wfList);
      setAgents(agList);

      if (!selectedDatasetId && ds.length > 0) {
        setSelectedDatasetId(ds[0].id);
      }
      if (!selectedTargetId) {
        if (wfList.length > 0) {
          setTargetType("workflow");
          setSelectedTargetId(wfList[0].id);
        } else if (agList.length > 0) {
          setTargetType("agent");
          setSelectedTargetId(agList[0].id);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evaluation data.");
    } finally {
      setLoading(false);
    }
  }, [selectedDatasetId, selectedTargetId]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSelectRun = async (run: EvaluationRun) => {
    setSelectedRun(run);
    setLoadingResults(true);
    try {
      const results = await getEvaluationResults(run.id);
      setCaseResults(results);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load case results.");
    } finally {
      setLoadingResults(false);
    }
  };

  const handleStartEvaluation = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDatasetId || !selectedTargetId) {
      setError("Please select both a dataset and a target workflow or agent.");
      return;
    }
    setRunningEval(true);
    setError(null);
    try {
      const run = await startEvaluation({
        dataset_id: selectedDatasetId,
        workflow_id: targetType === "workflow" ? selectedTargetId : undefined,
        agent_id: targetType === "agent" ? selectedTargetId : undefined,
        scoring_method: scoringMethod,
        pass_threshold: passThreshold,
        use_llm_judge: useLlmJudge,
      });
      await loadAll();
      await handleSelectRun(run);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Evaluation run failed.");
    } finally {
      setRunningEval(false);
    }
  };

  const openNewDatasetForm = () => {
    setEditingDatasetId(null);
    setDsName("");
    setDsDesc("");
    setDsCases([{ input: "", expected_output: "", criteria: "" }]);
    setShowDatasetForm(true);
  };

  const openEditDatasetForm = (ds: EvaluationDataset) => {
    setEditingDatasetId(ds.id);
    setDsName(ds.name);
    setDsDesc(ds.description || "");
    setDsCases(
      ds.test_cases.length > 0
        ? ds.test_cases.map((tc) => ({
            id: tc.id,
            input: typeof tc.input === "string" ? tc.input : JSON.stringify(tc.input),
            expected_output:
              tc.expected_output == null
                ? ""
                : typeof tc.expected_output === "string"
                ? tc.expected_output
                : JSON.stringify(tc.expected_output),
            criteria: tc.criteria || "",
          }))
        : [{ input: "", expected_output: "", criteria: "" }]
    );
    setShowDatasetForm(true);
  };

  const handleSaveDataset = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!dsName.trim()) return;
    setSavingDataset(true);
    setError(null);
    try {
      const cleanedCases = dsCases
        .filter((c) => String(c.input ?? "").trim().length > 0)
        .map((c) => ({
          id: c.id,
          input: c.input,
          expected_output:
            String(c.expected_output ?? "").trim().length > 0 ? c.expected_output : undefined,
          criteria: String(c.criteria ?? "").trim().length > 0 ? c.criteria : undefined,
        }));

      if (editingDatasetId) {
        await updateDataset(editingDatasetId, {
          name: dsName.trim(),
          description: dsDesc.trim() || undefined,
          test_cases: cleanedCases,
        });
      } else {
        const created = await createDataset({
          name: dsName.trim(),
          description: dsDesc.trim() || undefined,
          test_cases: cleanedCases,
        });
        setSelectedDatasetId(created.id);
      }
      setShowDatasetForm(false);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save dataset.");
    } finally {
      setSavingDataset(false);
    }
  };

  const handleDeleteDataset = async (id: string) => {
    setError(null);
    try {
      await deleteDataset(id);
      if (selectedDatasetId === id) setSelectedDatasetId("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete dataset.");
    }
  };

  const statusBadge = (status: string) => {
    switch (status) {
      case "completed":
      case "passed":
        return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
      case "partial":
        return "bg-amber-500/15 text-amber-300 border-amber-500/30";
      case "failed":
      case "error":
        return "bg-rose-500/15 text-rose-300 border-rose-500/30";
      default:
        return "bg-cyan-500/15 text-cyan-300 border-cyan-500/30";
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold text-cyan-50">Agent Evaluation</h2>
          <p className="text-sm text-cyan-200/60">
            Manage test datasets, run deterministic + LLM-as-a-Judge evaluations, and inspect case results.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={openNewDatasetForm}
            className="rounded-lg border border-cyan-400/30 bg-cyan-500/15 px-3.5 py-2 text-sm font-medium text-cyan-200 hover:bg-cyan-500/25 transition"
          >
            + New Dataset
          </button>
          <button
            onClick={loadAll}
            disabled={loading}
            className="rounded-lg border border-slate-700 bg-slate-900/70 px-3 py-2 text-sm text-cyan-200/80 hover:bg-slate-800 transition disabled:opacity-50"
          >
            Refresh
          </button>
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-950/40 px-4 py-3 text-sm text-rose-200">
          {error}
        </div>
      )}

      {/* Aggregate Metrics */}
      <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
        <div className="rounded-xl border border-cyan-500/20 bg-slate-950/60 p-4">
          <div className="text-xs uppercase tracking-wider text-cyan-300/60">Total Runs</div>
          <div className="mt-1 text-2xl font-semibold text-cyan-50">
            {metrics ? metrics.total_runs : "—"}
          </div>
        </div>
        <div className="rounded-xl border border-cyan-500/20 bg-slate-950/60 p-4">
          <div className="text-xs uppercase tracking-wider text-cyan-300/60">Average Score</div>
          <div className="mt-1 text-2xl font-semibold text-cyan-300">
            {metrics?.average_score != null ? `${metrics.average_score}%` : "N/A"}
          </div>
        </div>
        <div className="rounded-xl border border-cyan-500/20 bg-slate-950/60 p-4">
          <div className="text-xs uppercase tracking-wider text-cyan-300/60">Average Pass Rate</div>
          <div className="mt-1 text-2xl font-semibold text-emerald-300">
            {metrics?.average_pass_rate != null ? `${metrics.average_pass_rate}%` : "N/A"}
          </div>
        </div>
        <div className="rounded-xl border border-cyan-500/20 bg-slate-950/60 p-4">
          <div className="text-xs uppercase tracking-wider text-cyan-300/60">Cases Evaluated</div>
          <div className="mt-1 text-2xl font-semibold text-cyan-50">
            {metrics ? metrics.total_cases_evaluated : "—"}
          </div>
        </div>
      </div>

      {/* Dataset Editor Modal/Drawer */}
      {showDatasetForm && (
        <form
          onSubmit={handleSaveDataset}
          className="rounded-xl border border-cyan-400/30 bg-slate-950/90 p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h3 className="text-base font-semibold text-cyan-100">
              {editingDatasetId ? "Edit Dataset" : "Create Evaluation Dataset"}
            </h3>
            <button
              type="button"
              onClick={() => setShowDatasetForm(false)}
              className="text-xs text-cyan-300/70 hover:text-cyan-100"
            >
              Cancel
            </button>
          </div>
          <div className="grid gap-3 md:grid-cols-2">
            <input
              type="text"
              required
              placeholder="Dataset Name"
              value={dsName}
              onChange={(e) => setDsName(e.target.value)}
              className="rounded-lg border border-cyan-500/25 bg-slate-900/80 px-3 py-2 text-sm text-cyan-50 outline-none focus:border-cyan-400"
            />
            <input
              type="text"
              placeholder="Description (optional)"
              value={dsDesc}
              onChange={(e) => setDsDesc(e.target.value)}
              className="rounded-lg border border-cyan-500/25 bg-slate-900/80 px-3 py-2 text-sm text-cyan-50 outline-none focus:border-cyan-400"
            />
          </div>

          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium uppercase tracking-wider text-cyan-300/70">
                Test Cases
              </span>
              <button
                type="button"
                onClick={() =>
                  setDsCases([...dsCases, { input: "", expected_output: "", criteria: "" }])
                }
                className="text-xs text-cyan-300 hover:text-cyan-100"
              >
                + Add Case
              </button>
            </div>
            {dsCases.map((tc, idx) => (
              <div key={idx} className="grid gap-2 rounded-lg border border-slate-800 bg-slate-900/50 p-3 md:grid-cols-3">
                <input
                  type="text"
                  placeholder="Input prompt or JSON"
                  value={String(tc.input ?? "")}
                  onChange={(e) => {
                    const next = [...dsCases];
                    next[idx] = { ...next[idx], input: e.target.value };
                    setDsCases(next);
                  }}
                  className="rounded border border-slate-700 bg-slate-950/70 px-2.5 py-1.5 text-xs text-cyan-50"
                />
                <input
                  type="text"
                  placeholder="Expected output (optional)"
                  value={String(tc.expected_output ?? "")}
                  onChange={(e) => {
                    const next = [...dsCases];
                    next[idx] = { ...next[idx], expected_output: e.target.value };
                    setDsCases(next);
                  }}
                  className="rounded border border-slate-700 bg-slate-950/70 px-2.5 py-1.5 text-xs text-cyan-50"
                />
                <div className="flex gap-2">
                  <input
                    type="text"
                    placeholder="Criteria / rubric (optional)"
                    value={String(tc.criteria ?? "")}
                    onChange={(e) => {
                      const next = [...dsCases];
                      next[idx] = { ...next[idx], criteria: e.target.value };
                      setDsCases(next);
                    }}
                    className="flex-1 rounded border border-slate-700 bg-slate-950/70 px-2.5 py-1.5 text-xs text-cyan-50"
                  />
                  {dsCases.length > 1 && (
                    <button
                      type="button"
                      onClick={() => setDsCases(dsCases.filter((_, i) => i !== idx))}
                      className="text-xs text-rose-400 hover:text-rose-300"
                    >
                      Remove
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={savingDataset}
              className="rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 hover:bg-cyan-400 transition disabled:opacity-50"
            >
              {savingDataset ? "Saving..." : "Save Dataset"}
            </button>
          </div>
        </form>
      )}

      {/* Run Evaluation Form + Dataset List */}
      <div className="grid gap-6 lg:grid-cols-3">
        {/* Start Evaluation */}
        <form
          onSubmit={handleStartEvaluation}
          className="rounded-xl border border-cyan-500/20 bg-slate-950/60 p-5 space-y-4"
        >
          <h3 className="text-base font-semibold text-cyan-100">Run Evaluation</h3>

          <div>
            <label className="block text-xs text-cyan-300/70 mb-1">Dataset</label>
            <select
              value={selectedDatasetId}
              onChange={(e) => setSelectedDatasetId(e.target.value)}
              className="w-full rounded-lg border border-cyan-500/25 bg-slate-900/90 px-3 py-2 text-sm text-cyan-50"
            >
              <option value="">Select dataset...</option>
              {datasets.map((ds) => (
                <option key={ds.id} value={ds.id}>
                  {ds.name} ({ds.test_cases.length} cases)
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs text-cyan-300/70 mb-1">Target Type</label>
              <select
                value={targetType}
                onChange={(e) => {
                  const next = e.target.value as "workflow" | "agent";
                  setTargetType(next);
                  setSelectedTargetId(
                    next === "workflow" ? workflows[0]?.id || "" : agents[0]?.id || ""
                  );
                }}
                className="w-full rounded-lg border border-cyan-500/25 bg-slate-900/90 px-3 py-2 text-sm text-cyan-50"
              >
                <option value="workflow">Workflow</option>
                <option value="agent">Agent</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-cyan-300/70 mb-1">
                {targetType === "workflow" ? "Workflow" : "Agent"}
              </label>
              <select
                value={selectedTargetId}
                onChange={(e) => setSelectedTargetId(e.target.value)}
                className="w-full rounded-lg border border-cyan-500/25 bg-slate-900/90 px-3 py-2 text-sm text-cyan-50"
              >
                <option value="">Select...</option>
                {(targetType === "workflow" ? workflows : agents).map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2">
            <div>
              <label className="block text-xs text-cyan-300/70 mb-1">Scoring Method</label>
              <select
                value={scoringMethod}
                onChange={(e) => setScoringMethod(e.target.value as ScoringMethod)}
                className="w-full rounded-lg border border-cyan-500/25 bg-slate-900/90 px-3 py-2 text-sm text-cyan-50"
              >
                <option value="hybrid">Hybrid</option>
                <option value="exact_match">Exact Match</option>
                <option value="semantic">Semantic</option>
                <option value="task_completion">Task Completion</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-cyan-300/70 mb-1">Pass Threshold (%)</label>
              <input
                type="number"
                min={0}
                max={100}
                value={passThreshold}
                onChange={(e) => setPassThreshold(Number(e.target.value))}
                className="w-full rounded-lg border border-cyan-500/25 bg-slate-900/90 px-3 py-2 text-sm text-cyan-50"
              />
            </div>
          </div>

          <label className="flex items-center gap-2 text-sm text-cyan-200/80">
            <input
              type="checkbox"
              checked={useLlmJudge}
              onChange={(e) => setUseLlmJudge(e.target.checked)}
              className="rounded border-cyan-500/40 bg-slate-900"
            />
            Enable LLM-as-a-Judge
          </label>

          <button
            type="submit"
            disabled={runningEval || !selectedDatasetId || !selectedTargetId}
            className="w-full rounded-lg bg-cyan-500 px-4 py-2.5 text-sm font-semibold text-slate-950 hover:bg-cyan-400 transition disabled:opacity-50"
          >
            {runningEval ? "Running Evaluation..." : "Start Evaluation"}
          </button>
        </form>

        {/* Datasets List */}
        <div className="lg:col-span-2 rounded-xl border border-cyan-500/20 bg-slate-950/60 p-5">
          <h3 className="text-base font-semibold text-cyan-100 mb-3">Evaluation Datasets</h3>
          {loading ? (
            <p className="text-sm text-cyan-200/60">Loading datasets...</p>
          ) : datasets.length === 0 ? (
            <p className="text-sm text-cyan-200/60">
              No datasets yet. Click &quot;+ New Dataset&quot; to create one.
            </p>
          ) : (
            <div className="space-y-2.5 max-h-72 overflow-y-auto pr-1">
              {datasets.map((ds) => (
                <div
                  key={ds.id}
                  className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-900/60 px-3.5 py-2.5"
                >
                  <div>
                    <div className="text-sm font-medium text-cyan-50">{ds.name}</div>
                    <div className="text-xs text-cyan-200/60">
                      {ds.test_cases.length} test case{ds.test_cases.length === 1 ? "" : "s"}
                      {ds.description ? ` · ${ds.description}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => openEditDatasetForm(ds)}
                      className="text-xs text-cyan-300 hover:text-cyan-100"
                    >
                      Edit
                    </button>
                    <button
                      onClick={() => handleDeleteDataset(ds.id)}
                      className="text-xs text-rose-400 hover:text-rose-300"
                    >
                      Delete
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Evaluation History & Case Results */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-cyan-500/20 bg-slate-950/60 p-5">
          <h3 className="text-base font-semibold text-cyan-100 mb-3">Evaluation History</h3>
          {runs.length === 0 ? (
            <p className="text-sm text-cyan-200/60">No evaluation runs recorded yet.</p>
          ) : (
            <div className="space-y-2 max-h-96 overflow-y-auto pr-1">
              {runs.map((run) => (
                <button
                  key={run.id}
                  onClick={() => handleSelectRun(run)}
                  className={`w-full text-left rounded-lg border px-3 py-2.5 transition ${
                    selectedRun?.id === run.id
                      ? "border-cyan-400/60 bg-cyan-500/10"
                      : "border-slate-800 bg-slate-900/50 hover:border-cyan-500/30"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-medium text-cyan-50 truncate">
                      {run.dataset_name || run.name || run.id}
                    </span>
                    <span className={`rounded-full border px-2 py-0.5 text-[11px] ${statusBadge(run.status)}`}>
                      {run.status}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center justify-between text-xs text-cyan-200/60">
                    <span>
                      Score: {run.overall_score != null ? `${run.overall_score}%` : "N/A"}
                    </span>
                    <span>
                      {run.passed_cases}/{run.total_cases} passed
                    </span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Case Results */}
        <div className="lg:col-span-2 rounded-xl border border-cyan-500/20 bg-slate-950/60 p-5">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-base font-semibold text-cyan-100">
              {selectedRun ? `Case Results · ${selectedRun.dataset_name || selectedRun.id}` : "Case Results"}
            </h3>
            {selectedRun && (
              <span className="text-xs text-cyan-200/70">
                Overall: {selectedRun.overall_score != null ? `${selectedRun.overall_score}%` : "N/A"} · Pass Rate:{" "}
                {selectedRun.pass_rate != null ? `${selectedRun.pass_rate}%` : "N/A"}
              </span>
            )}
          </div>

          {!selectedRun ? (
            <p className="text-sm text-cyan-200/60">
              Select an evaluation run from history to inspect individual case scores and judge feedback.
            </p>
          ) : loadingResults ? (
            <p className="text-sm text-cyan-200/60">Loading case results...</p>
          ) : caseResults.length === 0 ? (
            <p className="text-sm text-cyan-200/60">No case results found for this run.</p>
          ) : (
            <div className="space-y-3 max-h-96 overflow-y-auto pr-1">
              {caseResults.map((res) => (
                <div
                  key={res.id}
                  className="rounded-lg border border-slate-800 bg-slate-900/60 p-3.5 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-mono text-cyan-300/80">{res.case_id}</span>
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-cyan-200/80">
                        Score: {res.scores.overall_score != null ? `${res.scores.overall_score}%` : "N/A"}
                      </span>
                      <span className={`rounded-full border px-2 py-0.5 text-[11px] ${statusBadge(res.status)}`}>
                        {res.status}
                      </span>
                    </div>
                  </div>
                  <div className="grid gap-2 text-xs md:grid-cols-2">
                    <div className="rounded bg-slate-950/60 p-2 text-cyan-100/80">
                      <span className="text-cyan-400/70">Input: </span>
                      {typeof res.input === "string" ? res.input : JSON.stringify(res.input)}
                    </div>
                    <div className="rounded bg-slate-950/60 p-2 text-cyan-100/80">
                      <span className="text-cyan-400/70">Actual: </span>
                      {res.actual_output != null
                        ? typeof res.actual_output === "string"
                          ? res.actual_output
                          : JSON.stringify(res.actual_output)
                        : res.error || "—"}
                    </div>
                  </div>
                  {res.judge_feedback && (
                    <div className="rounded bg-cyan-950/30 border border-cyan-500/20 p-2 text-xs text-cyan-200/80">
                      <span className="font-medium text-cyan-300">
                        Judge ({res.judge_feedback.score != null ? `${res.judge_feedback.score}%` : "Unavailable"}):{" "}
                      </span>
                      {res.judge_feedback.reasoning}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
