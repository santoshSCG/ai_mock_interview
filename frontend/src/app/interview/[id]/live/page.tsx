import { Suspense } from "react";

import { LiveInterview } from "./LiveInterview";

async function Live({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <LiveInterview id={id} />;
}

export default function LiveInterviewPage({ params }: PageProps<"/interview/[id]/live">) {
  return (
    <Suspense fallback={<p className="text-slate-600">Loading interview</p>}>
      <Live params={params} />
    </Suspense>
  );
}
