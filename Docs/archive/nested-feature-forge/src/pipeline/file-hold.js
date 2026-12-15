/**
 * File hold logic for feature-forge pipeline
 * Checks if all dependencies are satisfied before allowing a file operation
 */

const { resolveDeps } = require('./deps-resolver');

/**
 * Check if a task can be filed based on its dependencies
 * @param {Object} task - Task object with optional dependsOn array
 * @param {Object} context - Context object containing repository information
 * @returns {Object} Result with canFile boolean and optional holdReason
 */
function canFile(task, context) {
  // Validate inputs
  if (!task || typeof task !== 'object') {
    throw new TypeError('task must be an object');
  }

  if (!context || typeof context !== 'object') {
    throw new TypeError('context must be an object');
  }

  // If no dependsOn field or it's empty, task can be filed
  if (!task.dependsOn || !Array.isArray(task.dependsOn) || task.dependsOn.length === 0) {
    return { canFile: true };
  }

  // Convert task IDs to dependency format for resolveDeps
  const deps = task.dependsOn.map(taskId => ({
    entryName: taskId,
    ffId: taskId
  }));

  // Use resolveDeps to check each dependency
  const results = resolveDeps(deps, context);

  // Find unresolved dependencies
  const unresolved = results.filter(r => !r.resolved && !r.ffExists);

  if (unresolved.length > 0) {
    const missingDep = unresolved[0];
    const depIdentifier = missingDep.dep.entryName || missingDep.dep.ffId;
    return {
      canFile: false,
      holdReason: `Dependency not met: ${depIdentifier}`
    };
  }

  return { canFile: true };
}

module.exports = { canFile };
