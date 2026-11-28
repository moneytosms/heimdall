"use client";

import { useParams } from "next/navigation";
import { AgentDetailPage } from "@/components/release-diff";

export default function AgentRoute() {
  const params = useParams<{ id: string }>();
  return <AgentDetailPage id={params.id} />;
}
