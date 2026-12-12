"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { ErrorBanner, errorText } from "@/components/ErrorBanner";
import { api, type Meta, type ProfileSummary } from "@/lib/api";

const MAX_CV_BYTES = 5 * 1024 * 1024;

export function SetupForm() {
  const router = useRouter();
  const [meta, setMeta] = useState<Meta | null>(null);
  const [interviewId, setInterviewId] = useState<string | null>(null);
  const [summary, setSummary] = useState<ProfileSummary | null>(null);
  const [role, setRole] = useState("ml_engineer");
  const [interviewType, setInterviewType] = useState("cv_screening");
  const [jobDescription, setJobDescription] = useState("");
  const [mode, setMode] = useState<"voice" | "text">("voice");
  const voiceAvailable = meta?.voice_mode_enabled ?? true;
  const effectiveMode = voiceAvailable ? mode : "text";
  const [busy, setBusy] = useState<"upload" | "start" | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api.meta().then(setMeta, (err: unknown) => setError(errorText(err)));
  }, []);

  async function onFile(file: File | undefined) {
    if (!file) return;
    setError(null);
    setSummary(null);
    setInterviewId(null);
    if (file.size > MAX_CV_BYTES) {
      setError("The file is larger than 5 MB.");
      return;
    }
    setBusy("upload");
    try {
      const created = await api.uploadCv(file);
      setInterviewId(created.id);
      setSummary(created.profile_summary);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  async function onStart() {
    if (!interviewId) return;
    setError(null);
    setBusy("start");
    try {
      await api.configure(interviewId, {
        target_role: role,
        interview_type: interviewType,
        job_description: jobDescription.trim() || null,
      });
      router.push(
        effectiveMode === "voice" ? `/interview/${interviewId}/live` : `/interview/${interviewId}`,
      );
    } catch (err) {
      setError(errorText(err));
      setBusy(null);
    }
  }

  const canStart = !!interviewId && !!role && !!interviewType && busy === null;

  return (
    <div className="space-y-8">
      <ErrorBanner message={error} />

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">1. Upload your CV</h2>
        <label className="block">
          <span className="text-sm text-slate-600">PDF or DOCX, up to 5 MB</span>
          <input
            type="file"
            accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={(e) => onFile(e.target.files?.[0])}
            disabled={busy !== null}
            className="mt-1 block w-full text-sm file:mr-4 file:rounded-lg file:border-0 file:bg-indigo-50 file:px-4 file:py-2 file:text-indigo-700"
            data-testid="cv-input"
          />
        </label>
        {busy === "upload" && (
          <p className="text-slate-600">Reading your CV. This takes a few seconds.</p>
        )}
        {summary && (
          <div
            className="rounded-lg border border-slate-200 bg-white p-4"
            data-testid="profile-summary"
          >
            <p className="font-medium">{summary.headline ?? "Profile parsed"}</p>
            {summary.total_years_experience !== null && (
              <p className="text-sm text-slate-600">
                About {summary.total_years_experience} years of experience
              </p>
            )}
            {summary.recent_roles.length > 0 && (
              <ul className="mt-2 list-disc pl-5 text-sm">
                {summary.recent_roles.map((r) => (
                  <li key={r}>{r}</li>
                ))}
              </ul>
            )}
            {summary.top_skills.length > 0 && (
              <p className="mt-2 text-sm text-slate-600">Skills: {summary.top_skills.join(", ")}</p>
            )}
          </div>
        )}
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">2. Choose the role</h2>
        <select
          value={role}
          onChange={(e) => setRole(e.target.value)}
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
          aria-label="Target role"
        >
          {(meta?.roles ?? [{ id: "ml_engineer", label: "ML Engineer", enabled: true }]).map(
            (r) => (
              <option key={r.id} value={r.id} disabled={!r.enabled}>
                {r.label}
              </option>
            ),
          )}
        </select>
        <label className="block">
          <span className="text-sm text-slate-600">Job description (optional)</span>
          <textarea
            value={jobDescription}
            onChange={(e) => setJobDescription(e.target.value)}
            maxLength={10000}
            rows={4}
            className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
          />
        </label>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">3. Choose the interview</h2>
        <select
          value={interviewType}
          onChange={(e) => setInterviewType(e.target.value)}
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
          aria-label="Interview type"
        >
          {(
            meta?.interview_types ?? [
              { id: "cv_screening", label: "CV screening first round", enabled: true },
            ]
          ).map((t) => (
            <option key={t.id} value={t.id} disabled={!t.enabled}>
              {t.label}
            </option>
          ))}
        </select>
        <select
          value={effectiveMode}
          onChange={(e) => setMode(e.target.value as "voice" | "text")}
          className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2"
          aria-label="Interview mode"
        >
          <option value="voice" disabled={!voiceAvailable}>
            Voice conversation (speak with the AI interviewer)
          </option>
          <option value="text">Text chat (read questions, answer by voice clip or typing)</option>
        </select>
      </section>

      <button
        type="button"
        onClick={onStart}
        disabled={!canStart}
        className="rounded-lg bg-indigo-600 px-6 py-3 font-medium text-white enabled:hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {busy === "start" ? "Starting" : "Start"}
      </button>
    </div>
  );
}
