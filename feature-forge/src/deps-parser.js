/**
 * Dependencies parser for feature-forge entries.
 *
 * Parses and formats dependency strings in the format:
 * '<entry-slug>#FF-n' where entry-slug is an identifier and n is a number.
 * Supports multiple comma-separated dependencies.
 *
 * @module deps-parser
 */

const DEP_PATTERN = /^([^,]+)#FF-(\d+)$/;

/**
 * Parse a dependency string into an array of dependency objects.
 *
 * @param {string} depsString - Comma-separated dependency string.
 * @returns {Array<{slug: string, n: number}>} Array of parsed dependencies.
 * @throws {Error} If the format is invalid.
 */
function parseDeps(depsString) {
  if (typeof depsString !== 'string') {
    throw new Error('depsString must be a string');
  }

  if (depsString.trim() === '') {
    return [];
  }

  const parts = depsString.split(',');
  const deps = [];

  for (const part of parts) {
    const trimmed = part.trim();
    if (trimmed === '') {
      throw new Error('Empty dependency in comma-separated list');
    }

    const match = DEP_PATTERN.exec(trimmed);
    if (!match) {
      throw new Error(
        `Invalid dependency format: '${trimmed}'. Expected '<entry-slug>#FF-n'`
      );
    }

    const slug = match[1];
    const n = parseInt(match[2], 10);

    deps.push({ slug, n });
  }

  return deps;
}

/**
 * Format an array of dependency objects into a string.
 *
 * @param {Array<{slug: string, n: number}>} deps - Array of dependency objects.
 * @returns {string} Formatted dependency string.
 * @throws {Error} If deps is not an array or entries are malformed.
 */
function formatDeps(deps) {
  if (!Array.isArray(deps)) {
    throw new Error('deps must be an array');
  }

  return deps
    .map((dep) => {
      if (!dep || typeof dep.slug !== 'string' || typeof dep.n !== 'number') {
        throw new Error(
          'Each dep must have slug (string) and n (number)'
        );
      }
      return `${dep.slug}#FF-${dep.n}`;
    })
    .join(',');
}

module.exports = { parseDeps, formatDeps };
