const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '');

export class ApiError extends Error {
  constructor(message: string, public readonly status: number) {
    super(message);
    this.name = 'ApiError';
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (!API_BASE_URL) throw new ApiError('The FogMode API has not been configured.', 0);

  const response = await fetch(`${API_BASE_URL}/v1${path}`, {
    ...init,
    headers: { Accept: 'application/json', ...init?.headers },
  });

  if (!response.ok) {
    let message = `FogMode API request failed (${response.status}).`;
    try {
      const body = await response.json() as { message?: string; detail?: string };
      message = body.message ?? body.detail ?? message;
    } catch {
      // Keep the status-based message when the server returns no JSON body.
    }
    throw new ApiError(message, response.status);
  }

  return response.json() as Promise<T>;
}
