import { Suspense } from "react";

import { ReportView } from "./ReportView";

async function Report({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <ReportView id={id} />;
}

export default function ReportPage({ params }: PageProps<"/interview/[id]/report">) {
  return (
    <Suspense fallback={<p className="text-slate-600">Loading report</p>}>
      <Report params={params} />
    </Suspense>
  );
}
