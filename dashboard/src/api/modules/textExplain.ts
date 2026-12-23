import { request } from "../request";

/**
 * Explain a selection with the caller's own model.
 *
 * The model is the one the user picked for explaining in Settings → Models;
 * the server resolves it, so the dashboard does not have to know which
 * provider answers.
 */
export interface ExplainRequest {
  text: string;
  /** Model ref override; omit to use the user's saved explain model. */
  model?: string | null;
}

export interface ExplainResponse {
  text: string;
  model?: string | null;
}

export const textExplainApi = {
  explain: (body: ExplainRequest) =>
    request<ExplainResponse>("/text/explain", {
      method: "POST",
      body: JSON.stringify({
        text: body.text,
        ...(body.model ? { model: body.model } : {}),
      }),
    }),
};
