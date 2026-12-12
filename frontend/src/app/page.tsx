import Link from "next/link";

export default function Home() {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold">Practise your first-round screening interview</h1>
      <p className="text-lg text-slate-700">
        Upload your CV, pick a role, and answer questions from an AI interviewer by voice or by
        typing. At the end you get a feedback report with evidence from your own answers.
      </p>
      <ul className="list-disc space-y-1 pl-6 text-slate-700">
        <li>The interviewer is an AI, not a person. It does not represent a real company.</li>
        <li>About 15 minutes, 6 to 10 questions, based on your CV.</li>
        <li>
          Your CV and transcript are used only for this interview, deleted after 30 days, and you
          can delete them yourself at any time. Voice recordings are transcribed and not stored.
        </li>
      </ul>
      <Link
        href="/setup"
        className="inline-block rounded-lg bg-indigo-600 px-5 py-3 font-medium text-white hover:bg-indigo-700"
      >
        Start a mock interview
      </Link>
    </div>
  );
}
