/**
 * Dependencies resolver for feature-forge pipeline
 * Resolves cross-entry dependencies and checks if referenced entries exist
 */

const { getTaskById } = require('./lookup-across-repos');

/**
 * Resolve dependencies for a set of parsed deps
 * @param {Array} deps - Array of parsed dependency objects from deps-parser
 * @param {Object} context - Context object containing repository information
 * @returns {Array} Array of resolution results for each dependency
 */
function resolveDeps(deps, context) {
  if (!Array.isArray(deps)) {
    throw new TypeError('deps must be an array');
  }

  if (!context || typeof context !== 'object') {
    throw new TypeError('context must be an object');
  }

  return deps.map(dep => {
    const result = {
      dep,
      resolved: false,
      entry: null,
      ffExists: false,
      error: null
    };

    try {
      // Check if the referenced entry exists in the current repository
      if (context.repo && context.repo.getEntry) {
        result.entry = context.repo.getEntry(dep.entryName);
        result.resolved = !!result.entry;
      }

      // Check if FF-n exists using cross-repo lookup
      if (dep.ffId) {
        const task = getTaskById(dep.ffId);
        result.ffExists = !!task;
      }

      if (!result.resolved && !result.ffExists) {
        result.error = `Dependency not found: ${dep.entryName || dep.ffId}`;
      }
    } catch (err) {
      result.error = err.message;
    }

    return result;
  });
}

/**
 * Check if all dependencies are resolved
 * @param {Array} results - Array of resolution results from resolveDeps
 * @returns {Object} Object with resolved (boolean) and missing (array) properties
 */
function checkDepsResolved(results) {
  const missing = results.filter(r => !r.resolved && !r.ffExists);
  return {
    resolved: missing.length === 0,
    missing
  };
}

module.exports = {
  resolveDeps,
  checkDepsResolved
};
