// Typed client for the FastAPI backend. Types mirror backend/app/models.

export type Stage =
  | "intro"
  | "cv_walkthrough"
  | "probe_claims"
  | "motivation_fit"
  | "logistics"
  | "candidate_questions"
  | "close";

export type SessionState = "created" | "in_progress" | "completed" | "abandoned";

export interface ProfileSummary {
  headline: string | null;
  total_years_experience: number | null;
  recent_roles: string[];
  top_skills: string[];
}

export interface Option {
  id: string;
  label: string;
  enabled: boolean;
}

export interface Meta {
  roles: Option[];
  interview_types: Option[];
  voice_mode_enabled: boolean;
}

export interface Turn {
  speaker: "interviewer" | "candidate";
  text: string;
  timestamp: string;
  stage: Stage;
  topic: string | null;
  is_followup: boolean;
  source: "typed" | "voice" | "generated";
}

export interface InterviewView {
  id: string;
  state: SessionState;
  stage: Stage;
  target_role: string | null;
  interview_type: string | null;
  profile_summary: ProfileSummary;
  turns: Turn[];
  main_question_count: number;
  max_main_questions: number;
  started_at: string | null;
  has_report: boolean;
  mode: "text" | "live" | null;
}

export interface InterviewerMessage {
  text: string;
  stage: Stage;
  is_final: boolean;
  main_question_count: number;
  max_main_questions: number;
}

export interface EvidenceQuote {
  turn_index: number;
  quote: string;
}

export interface QuestionFeedback {
  question: string;
  answer_summary: string;
  score: number;
  notes: string;
  evidence: EvidenceQuote[];
}

export interface DimensionScore {
  score: number;
  rationale: string;
  evidence: EvidenceQuote[];
}

export type Outcome = "proceed" | "borderline" | "not_yet";

export interface FeedbackReport {
  outcome: Outcome;
  summary: string;
  per_question: QuestionFeedback[];
  dimensions: Record<
    | "communication_clarity"
    | "cv_consistency"
    | "depth_on_claimed_work"
    | "role_fit"
    | "motivation",
    DimensionScore
  >;
  strengths: string[];
  gaps_vs_role: string[];
  cv_suggestions: string[];
  prompt_version: string;
  model: string;
}

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api${path}`, init);
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  if (!res.ok) {
    throw new ApiError(res.status, await errorMessage(res));
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

async function errorMessage(res: Response): Promise<string> {
  try {
    const body: unknown = await res.json();
    if (body && typeof body === "object" && "detail" in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === "string") return detail;
    }
  } catch {
    // fall through
  }
  return `Request failed (${res.status}).`;
}

const json = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  meta: () => request<Meta>("/meta"),

  uploadCv: (file: File) => {
    const form = new FormData();
    form.append("cv", file);
    return request<{ id: string; profile_summary: ProfileSummary }>("/interviews", {
      method: "POST",
      body: form,
    });
  },

  configure: (
    id: string,
    body: { target_role: string; interview_type: string; job_description: string | null },
  ) => request<void>(`/interviews/${id}`, { ...json(body), method: "PATCH" }),

  get: (id: string) => request<InterviewView>(`/interviews/${id}`),

  start: (id: string) => request<InterviewerMessage>(`/interviews/${id}/start`, { method: "POST" }),

  answer: (id: string, text: string, source: "typed" | "voice") =>
    request<InterviewerMessage>(`/interviews/${id}/turns`, json({ text, source })),

  transcribe: (id: string, audio: Blob) => {
    const form = new FormData();
    form.append("audio", audio, "answer.webm");
    return request<{ text: string }>(`/interviews/${id}/transcriptions`, {
      method: "POST",
      body: form,
    });
  },

  end: (id: string) => request<void>(`/interviews/${id}/end`, { method: "POST" }),

  report: (id: string) => request<FeedbackReport>(`/interviews/${id}/report`),

  remove: (id: string) => request<void>(`/interviews/${id}`, { method: "DELETE" }),
};
