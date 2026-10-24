export class HubError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

export type PresignedPost = {
  url: string;
  fields: Record<string, string>;
};

export type ScanCreated = {
  job_id: string;
  status: string;
  upload?: PresignedPost;
  next?: string;
};

export type Job = {
  job_id: string;
  project: string;
  branch: string;
  status: string;
  source?: string;
  requester?: string;
  scan_types?: string[];
  created_at?: string;
  results?: Record<string, { counts?: Record<string, number>; gate_passed?: boolean; sarif_key?: string }>;
  report_links?: Record<string, string>;
  errors?: Record<string, string>;
};

export type FindingRecord = {
  fingerprint: string;
  status: string;
  severity?: string;
  scan_type?: string;
  first_seen?: string;
  last_seen?: string;
  fixed_at?: string;
  finding?: {
    rule_id?: string;
    message?: string;
    file?: string | null;
    line?: number | null;
    endpoint?: string | null;
    severity?: string;
  };
};

export type TargetCreated = {
  target_id: string;
  base_url: string;
  instructions: string;
  token: string;
};

async function readError(response: Response) {
  try {
    const body = (await response.json()) as { detail?: string; message?: string };
    return body.detail || body.message || response.statusText;
  } catch {
    return response.statusText || "Request failed";
  }
}

export async function hub<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/bff${path}`, {
    ...init,
    headers: {
      ...(init?.body ? { "content-type": "application/json" } : {}),
      ...init?.headers,
    },
  });
  if (!response.ok) throw new HubError(await readError(response), response.status);
  return (await response.json()) as T;
}
