import HomeOverview from "../features/home/HomeOverview";
import { TodayHome } from "../features/home/TodayHome";

export default async function HomePage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  // The running platform opens on the person's own day; the prototype build keeps its static overview.
  if (process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true") return <TodayHome />;
  return <HomeOverview searchParams={await searchParams} />;
}
