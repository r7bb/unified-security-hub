const DEFAULT_BRANCHES = ["main", "master", "develop"];

type ProjectBranches = { project: string; branches: string[] };

function unique(values: string[]) {
  return Array.from(new Set(values));
}

// The API's list is the truth once it answers: a project this browser remembers may be gone after a redeploy.
// While the list is loading or the API is down, the browser's own history keeps the dropdown useful.
export function projectOptions(server: ProjectBranches[] | undefined, recent: string[] | undefined) {
  return server ? server.map((item) => item.project) : unique(recent ?? []);
}

// A branch the project was never scanned on can still be typed; main, master and develop are always offered.
export function branchOptions(server: ProjectBranches[] | undefined, project: string, recent: string[] | undefined) {
  if (!server) return unique([...(recent ?? []), ...DEFAULT_BRANCHES]);
  const known = server.find((item) => item.project === project.trim())?.branches ?? [];
  return unique([...known, ...DEFAULT_BRANCHES]);
}
