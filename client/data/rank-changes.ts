/**
 * Client data layer for rank changes.
 *
 * Calls the server /api/rank-changes endpoints. Import from this module in UI
 * code; do not call the endpoints directly.
 */

export interface MoveRecord {
  timestamp: string;
  entry_id: string;
  [key: string]: unknown;
}

export interface UndoResult {
  status: "success" | "error" | "no_rank_changes";
  entry_id?: string;
  note?: string;
  error?: string;
}

const API_BASE = "/api";

/**
 * Fetch today's rank changes (newest first).
 */
export async function fetchTodayMoves(): Promise<MoveRecord[]> {
  const resp = await fetch(`${API_BASE}/rank-changes`);
  if (!resp.ok) {
    throw new Error(`fetchTodayMoves: ${resp.status} ${resp.statusText}`);
  }
  return resp.json() as Promise<MoveRecord[]>;
}

/**
 * Undo a rank change by posting the old position and creating a pin.
 */
export async function undoMove(
  entry_id: string,
  old_rank: number
): Promise<UndoResult> {
  const resp = await fetch(`${API_BASE}/rank-changes/undo`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ entry_id, old_rank }),
  });
  return resp.json() as Promise<UndoResult>;
}
