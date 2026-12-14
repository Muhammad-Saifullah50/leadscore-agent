import { Suspense } from "react";

import Dashboard from "./dashboard";

export default function DashboardPage() {
  return (
    <Suspense fallback={<div className="page"><p className="muted">Loading dashboard…</p></div>}>
      <Dashboard />
    </Suspense>
  );
}
