/**
 * Critical-state client for the dashboard critical routes.
 *
 * createCriticalClient(baseUrl) returns a client bound to the base URL the
 * caller supplies. Each function is a single request triggered by its caller;
 * nothing here polls or re-sends on its own.
 *
 * Every function resolves to {ok, status, body} for any HTTP status, so a 409
 * is returned as {ok: false, status: 409, body} and does not throw. Network
 * failures (fetch rejects) are not caught and propagate to the caller.
 *
 * Loads as a plain browser <script> (exposes createCriticalClient globally)
 * and as a CommonJS module under node --test.
 */

/**
 * Send one request and normalise the response.
 * @param {string} root - Base URL without a trailing slash.
 * @param {string} method - HTTP method.
 * @param {string} path - Path beginning with /api.
 * @param {object} [payload] - JSON body, if any.
 * @returns {Promise<{ok: boolean, status: number, body: any}>}
 */
async function request(root, method, path, payload) {
  const init = { method, headers: {} };
  if (payload !== undefined) {
    init.headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(payload);
  }
  const response = await fetch(`${root}${path}`, init);
  const text = await response.text();
  let body = null;
  if (text !== '') {
    try {
      body = JSON.parse(text);
    } catch (_err) {
      body = text;
    }
  }
  return { ok: response.ok, status: response.status, body };
}

/**
 * Create a critical-state client bound to one base URL.
 * @param {string} baseUrl - Dashboard origin or proxy path supplied by the caller.
 * @returns {{getCritical: Function, setCritical: Function, clearCritical: Function}}
 */
function createCriticalClient(baseUrl) {
  const root = String(baseUrl).replace(/\/+$/, '');

  /** GET /api/critical */
  function getCritical() {
    return request(root, 'GET', '/api/critical');
  }

  /**
   * POST /api/critical with {type: 'feature', id: slug, by}.
   * @param {string} slug - Feature slug.
   * @param {string} by - Actor name.
   */
  function setCritical(slug, by) {
    return request(root, 'POST', '/api/critical', { type: 'feature', id: slug, by });
  }

  /**
   * POST /api/critical/clear with {by}.
   * @param {string} by - Actor name.
   */
  function clearCritical(by) {
    return request(root, 'POST', '/api/critical/clear', { by });
  }

  return { getCritical, setCritical, clearCritical };
}

if (typeof module !== 'undefined' && module.exports) {
  module.exports = { createCriticalClient };
}
