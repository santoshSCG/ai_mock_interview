import { Suspense } from "react";

import { InterviewChat } from "./InterviewChat";

async function Chat({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <InterviewChat id={id} />;
}

export default function InterviewPage({ params }: PageProps<"/interview/[id]">) {
  return (
    <Suspense fallback={<p className="text-slate-600">Loading interview</p>}>
      <Chat params={params} />
    </Suspense>
  );
}
