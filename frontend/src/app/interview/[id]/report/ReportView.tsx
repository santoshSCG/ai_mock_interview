"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { ErrorBanner, errorText } from "@/components/ErrorBanner";
import { api, type FeedbackReport, type Outcome } from "@/lib/api";

const OUTCOME: Record<Outcome, { label: string; className: string }> = {
  proceed: { label: "Proceed", className: "bg-green-100 text-green-800" },
  borderline: { label: "Borderline", className: "bg-amber-100 text-amber-800" },
  not_yet: { label: "Not yet", className: "bg-red-100 text-red-800" },
};

const DIMENSION_LABELS: Record<keyof FeedbackReport["dimensions"], string> = {
  communication_clarity: "Communication clarity",
  cv_consistency: "Consistency with CV",
  depth_on_claimed_work: "Depth on claimed work",
  role_fit: "Role fit",
  motivation: "Motivation",
};

export function ReportView({ id }: { id: string }) {
  const [report, setReport] = useState<FeedbackReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [deleted, setDeleted] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const loadedRef = useRef(false);

  useEffect(() => {
    if (loadedRef.current) return;
    loadedRef.current = true;
    api.report(id).then(setReport, (err: unknown) => setError(errorText(err)));
  }, [id]);

  async function onDelete() {
    try {
      await api.remove(id);
      setDeleted(true);
      setReport(null);
    } catch (err) {
      setError(errorText(err));
    }
  }

  if (deleted) {
    return (
      <div className="space-y-4">
        <p data-testid="deleted">Your CV data, transcript and report have been deleted.</p>
        <Link href="/setup" className="text-indigo-700 underline">
          Start another interview
        </Link>
      </div>
    );
  }

  const deleteButton = (
    <button
      type="button"
      onClick={() => (confirmDelete ? void onDelete() : setConfirmDelete(true))}
      className="rounded-lg border border-red-300 px-5 py-2 font-medium text-red-700 hover:bg-red-50"
    >
      {confirmDelete ? "Confirm: delete everything" : "Delete my data"}
    </button>
  );

  if (!report) {
    if (!error) {
      return (
        <p className="text-slate-600">Preparing your feedback. This can take up to a minute.</p>
      );
    }
    // Deletion must stay available even when no report could be produced.
    return (
      <div className="space-y-4">
        <ErrorBanner message={error} />
        <div className="flex flex-wrap gap-3">
          <Link href={`/interview/${id}`} className="rounded-lg border border-slate-300 px-5 py-2">
            Back to the interview
          </Link>
          {deleteButton}
        </div>
      </div>
    );
  }

  const outcome = OUTCOME[report.outcome];

  return (
    <div className="space-y-8" data-testid="report">
      <section className="space-y-3">
        <div className="flex items-center gap-3">
          <h1 className="text-2xl font-bold">Your screening feedback</h1>
          <span className={`rounded-full px-3 py-1 text-sm font-medium ${outcome.className}`}>
            {outcome.label}
          </span>
        </div>
        <p className="text-slate-700">{report.summary}</p>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Scores</h2>
        <ul className="grid gap-3 sm:grid-cols-2">
          {(Object.keys(DIMENSION_LABELS) as (keyof FeedbackReport["dimensions"])[]).map((key) => {
            const dim = report.dimensions[key];
            return (
              <li key={key} className="rounded-lg border border-slate-200 bg-white p-4">
                <p className="font-medium">
                  {DIMENSION_LABELS[key]}: {dim.score}/5
                </p>
                <p className="text-sm text-slate-600">{dim.rationale}</p>
                <Evidence quotes={dim.evidence.map((e) => e.quote)} />
              </li>
            );
          })}
        </ul>
      </section>

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">Question by question</h2>
        <ol className="space-y-3">
          {report.per_question.map((q, i) => (
            <li key={i} className="rounded-lg border border-slate-200 bg-white p-4">
              <p className="font-medium">{q.question}</p>
              <p className="mt-1 text-sm text-slate-600">Your answer: {q.answer_summary}</p>
              <p className="mt-1 text-sm">
                <span className="font-medium">Score {q.score}/5.</span> {q.notes}
              </p>
              <Evidence quotes={q.evidence.map((e) => e.quote)} />
            </li>
          ))}
        </ol>
      </section>

      <ListSection title="Strengths" items={report.strengths} />
      <ListSection title="Gaps against the role" items={report.gaps_vs_role} />
      <ListSection title="Suggestions for your CV" items={report.cv_suggestions} />

      <ErrorBanner message={error} />

      <section className="flex flex-wrap gap-3 border-t border-slate-200 pt-6">
        <Link
          href="/setup"
          className="rounded-lg bg-indigo-600 px-5 py-2 font-medium text-white hover:bg-indigo-700"
        >
          Start another interview
        </Link>
        {deleteButton}
      </section>
      <p className="text-xs text-slate-400">
        Generated by {report.model} ({report.prompt_version}). AI feedback can be wrong; use it as
        practice guidance only.
      </p>
    </div>
  );
}

function Evidence({ quotes }: { quotes: string[] }) {
  if (quotes.length === 0) return null;
  return (
    <ul className="mt-2 space-y-1">
      {quotes.map((quote, i) => (
        <li key={i} className="border-l-2 border-slate-300 pl-2 text-sm italic text-slate-600">
          &ldquo;{quote}&rdquo;
        </li>
      ))}
    </ul>
  );
}

function ListSection({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <section className="space-y-2">
      <h2 className="text-lg font-semibold">{title}</h2>
      <ul className="list-disc space-y-1 pl-6">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </section>
  );
}
