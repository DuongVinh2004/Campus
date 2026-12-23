// A static import would send both workspaces with the page; the branch this build does not use is dropped with its import.
const loadWorkspace = async () => process.env.NEXT_PUBLIC_KNOWLEDGE_PLATFORM === "true"
  ? (await import("../../features/documents/OperationalServiceWorkspace")).OperationalServiceWorkspace
  : (await import("../../features/documents/ServiceWorkspace")).ServiceWorkspace;

export default async function ServicesPage() {
  const Workspace = await loadWorkspace();
  return <Workspace />;
}
