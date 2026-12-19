import { createFileRoute } from "@tanstack/react-router";
import { LearnIndex } from "@/forge2/learn/LearnIndex";

export const Route = createFileRoute("/learn")({
  head: () => ({
    meta: [{ title: "Learn — FinSight Forge" }, { name: "robots", content: "noindex" }],
  }),
  component: LearnIndex,
});
