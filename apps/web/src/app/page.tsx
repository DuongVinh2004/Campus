export default async function HomePage({ searchParams }: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  // The running platform opens on the person's own day; the prototype build keeps its static overview. A static import would
  // send both with the page; the branch this build does not use is dropped with its import.
  if (process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true") {
    const { TodayHome } = await import("../features/home/TodayHome");
    return <TodayHome />;
  } else {
    const { default: HomeOverview } = await import("../features/home/HomeOverview");
    return <HomeOverview searchParams={await searchParams} />;
  }
}
