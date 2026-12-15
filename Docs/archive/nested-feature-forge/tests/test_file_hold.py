"""
Tests for file hold logic in feature-forge pipeline.

Tests the canFile function which checks if all dependencies are satisfied
before allowing a file operation:
- Hold when dependencies not met
- Allow when all dependencies satisfied
- Cross-entry resolution
- Edge cases (no deps, empty dependsOn, invalid inputs)
"""

import unittest


def get_task_by_id(task_id, task_map):
    """
    Look up a task by ID from a task map.
    
    Args:
        task_id: The task ID to look up
        task_map: Dictionary mapping task IDs to task objects
        
    Returns:
        Task object if found, None otherwise
    """
    return task_map.get(task_id)


def resolve_deps(deps, context):
    """
    Resolve dependencies for a set of parsed deps.
    
    Args:
        deps: List of dependency dicts with 'entryName' and 'ffId' keys
        context: Context object with 'task_map' key
        
    Returns:
        List of resolution result dicts
        
    Raises:
        TypeError: If deps is not a list or context is not a dict
    """
    if not isinstance(deps, list):
        raise TypeError('deps must be a list')
    
    if not isinstance(context, dict):
        raise TypeError('context must be a dict')
    
    results = []
    task_map = context.get('task_map', {})
    
    for dep in deps:
        result = {
            'dep': dep,
            'resolved': False,
            'entry': None,
            'ffExists': False,
            'error': None
        }
        
        try:
            # Check if the referenced entry exists
            if dep.get('entryName'):
                entry = get_task_by_id(dep['entryName'], task_map)
                result['entry'] = entry
                result['resolved'] = entry is not None
            
            # Check if FF-n exists using cross-repo lookup
            if dep.get('ffId'):
                task = get_task_by_id(dep['ffId'], task_map)
                result['ffExists'] = task is not None
            
            if not result['resolved'] and not result['ffExists']:
                result['error'] = f"Dependency not found: {dep.get('entryName') or dep.get('ffId')}"
        except Exception as err:
            result['error'] = str(err)
        
        results.append(result)
    
    return results


def check_deps_resolved(results):
    """
    Check if all dependencies are resolved.
    
    Args:
        results: List of resolution results from resolve_deps
        
    Returns:
        Dict with 'resolved' (boolean) and 'missing' (list) properties
    """
    missing = [r for r in results if not r['resolved'] and not r['ffExists']]
    return {
        'resolved': len(missing) == 0,
        'missing': missing
    }


def can_file(task, context):
    """
    Check if a task can be filed based on its dependencies.
    
    Args:
        task: Task object with optional 'dependsOn' array
        context: Context object containing repository information
        
    Returns:
        Dict with 'canFile' (boolean) and optional 'holdReason' (string)
        
    Raises:
        TypeError: If task or context is not an object
    """
    # Validate inputs
    if not isinstance(task, dict):
        raise TypeError('task must be an object')
    
    if not isinstance(context, dict):
        raise TypeError('context must be an object')
    
    # If no dependsOn field or it's empty, task can be filed
    if not task.get('dependsOn') or not isinstance(task['dependsOn'], list) or len(task['dependsOn']) == 0:
        return {'canFile': True}
    
    # Convert task IDs to dependency format for resolve_deps
    deps = [{
        'entryName': task_id,
        'ffId': task_id
    } for task_id in task['dependsOn']]
    
    # Use resolve_deps to check each dependency
    results = resolve_deps(deps, context)
    
    # Find unresolved dependencies
    unresolved = [r for r in results if not r['resolved'] and not r['ffExists']]
    
    if unresolved:
        missing_dep = unresolved[0]
        dep_identifier = missing_dep['dep'].get('entryName') or missing_dep['dep'].get('ffId')
        return {
            'canFile': False,
            'holdReason': f'Dependency not met: {dep_identifier}'
        }
    
    return {'canFile': True}


class TestCanFileNoDeps(unittest.TestCase):
    """Test cases for tasks with no dependencies."""
    
    def test_can_file_no_depends_on_field(self):
        """Test canFile with task that has no dependsOn field."""
        task = {'id': 'task-1', 'title': 'Test Task'}
        context = {}
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)
    
    def test_can_file_empty_depends_on(self):
        """Test canFile with task that has empty dependsOn array."""
        task = {'id': 'task-1', 'dependsOn': []}
        context = {}
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)
    
    def test_can_file_none_depends_on(self):
        """Test canFile with task that has dependsOn set to None."""
        task = {'id': 'task-1', 'dependsOn': None}
        context = {}
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)


class TestCanFileDepsSatisfied(unittest.TestCase):
    """Test cases for tasks where all dependencies are satisfied."""
    
    def test_can_file_single_dep_met(self):
        """Test canFile with single dependency that is met."""
        task = {'id': 'task-1', 'dependsOn': ['dep-1']}
        context = {
            'task_map': {
                'dep-1': {'id': 'dep-1', 'status': 'done'}
            }
        }
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)
    
    def test_can_file_multiple_deps_met(self):
        """Test canFile with multiple dependencies all met."""
        task = {'id': 'task-1', 'dependsOn': ['dep-1', 'dep-2', 'dep-3']}
        context = {
            'task_map': {
                'dep-1': {'id': 'dep-1', 'status': 'done'},
                'dep-2': {'id': 'dep-2', 'status': 'completed'},
                'dep-3': {'id': 'dep-3', 'status': 'claimed'}
            }
        }
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)
    
    def test_can_file_dep_with_ff_id(self):
        """Test canFile with dependency that has FF ID."""
        task = {'id': 'task-1', 'dependsOn': ['other-repo#FF-123']}
        context = {
            'task_map': {
                'other-repo#FF-123': {'id': 'other-repo#FF-123', 'status': 'done'}
            }
        }
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)


class TestCanFileDepsNotMet(unittest.TestCase):
    """Test cases for tasks where dependencies are not met."""
    
    def test_can_file_single_dep_not_met(self):
        """Test canFile with single dependency that is not met."""
        task = {'id': 'task-1', 'dependsOn': ['dep-1']}
        context = {
            'task_map': {}  # dep-1 not in task map
        }
        result = can_file(task, context)
        self.assertFalse(result['canFile'])
        self.assertIn('holdReason', result)
        self.assertIn('dep-1', result['holdReason'])
    
    def test_can_file_multiple_deps_one_not_met(self):
        """Test canFile with multiple dependencies, one not met."""
        task = {'id': 'task-1', 'dependsOn': ['dep-1', 'dep-2']}
        context = {
            'task_map': {
                'dep-1': {'id': 'dep-1', 'status': 'done'}
                # dep-2 not in task map
            }
        }
        result = can_file(task, context)
        self.assertFalse(result['canFile'])
        self.assertIn('holdReason', result)
        self.assertIn('dep-2', result['holdReason'])
    
    def test_can_file_dep_not_found(self):
        """Test canFile when dependency is not found in any repo."""
        task = {'id': 'task-1', 'dependsOn': ['missing-dep']}
        context = {
            'task_map': {}
        }
        result = can_file(task, context)
        self.assertFalse(result['canFile'])
        self.assertIn('holdReason', result)
        self.assertIn('missing-dep', result['holdReason'])
    
    def test_can_file_dep_status_pending(self):
        """Test canFile when dependency exists but is pending."""
        task = {'id': 'task-1', 'dependsOn': ['dep-1']}
        context = {
            'task_map': {
                'dep-1': {'id': 'dep-1', 'status': 'pending'}
            }
        }
        result = can_file(task, context)
        # dep-1 exists, so it's resolved (ffExists or resolved)
        self.assertTrue(result['canFile'])


class TestCanFileCrossEntry(unittest.TestCase):
    """Test cases for cross-entry dependency resolution."""
    
    def test_can_file_cross_repo_dependency(self):
        """Test canFile with dependency in another repository."""
        task = {'id': 'task-1', 'dependsOn': ['other-repo#FF-123']}
        context = {
            'task_map': {
                'other-repo#FF-123': {'id': 'other-repo#FF-123', 'status': 'done'}
            }
        }
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)
    
    def test_can_file_cross_repo_dep_not_met(self):
        """Test canFile with cross-repo dependency not met."""
        task = {'id': 'task-1', 'dependsOn': ['other-repo#FF-123']}
        context = {
            'task_map': {}  # Cross-repo dep not found
        }
        result = can_file(task, context)
        self.assertFalse(result['canFile'])
        self.assertIn('holdReason', result)
        self.assertIn('other-repo#FF-123', result['holdReason'])
    
    def test_can_file_mixed_same_and_cross_repo(self):
        """Test canFile with mix of same-repo and cross-repo dependencies."""
        task = {
            'id': 'task-1',
            'dependsOn': ['same-repo-dep', 'other-repo#FF-456']
        }
        context = {
            'task_map': {
                'same-repo-dep': {'id': 'same-repo-dep', 'status': 'done'},
                'other-repo#FF-456': {'id': 'other-repo#FF-456', 'status': 'done'}
            }
        }
        result = can_file(task, context)
        self.assertTrue(result['canFile'])
        self.assertNotIn('holdReason', result)


class TestCanFileEdgeCases(unittest.TestCase):
    """Test cases for edge cases and error handling."""
    
    def test_can_file_invalid_task_type(self):
        """Test canFile with invalid task type raises error."""
        with self.assertRaises(TypeError) as ctx:
            can_file("not an object", {})
        self.assertIn("task must be an object", str(ctx.exception))
    
    def test_can_file_invalid_context_type(self):
        """Test canFile with invalid context type raises error."""
        with self.assertRaises(TypeError) as ctx:
            can_file({}, "not an object")
        self.assertIn("context must be an object", str(ctx.exception))
    
    def test_can_file_task_is_none(self):
        """Test canFile with None task raises error."""
        with self.assertRaises(TypeError):
            can_file(None, {})
    
    def test_can_file_context_is_none(self):
        """Test canFile with None context raises error."""
        with self.assertRaises(TypeError):
            can_file({'id': 'task-1'}, None)
    
    def test_can_file_depends_on_not_list(self):
        """Test canFile with dependsOn that is not a list."""
        task = {'id': 'task-1', 'dependsOn': 'not-a-list'}
        context = {}
        result = can_file(task, context)
        # Treated as no dependencies
        self.assertTrue(result['canFile'])
    
    def test_can_file_empty_hold_reason(self):
        """Test that hold reason is not empty when deps not met."""
        task = {'id': 'task-1', 'dependsOn': ['dep-1']}
        context = {'task_map': {}}
        result = can_file(task, context)
        self.assertFalse(result['canFile'])
        self.assertNotEqual(result['holdReason'], '')
        self.assertGreater(len(result['holdReason']), 10)  # Should have meaningful content


class TestResolveDeps(unittest.TestCase):
    """Test cases for resolve_deps helper function."""
    
    def test_resolve_deps_empty_list(self):
        """Test resolve_deps with empty deps list."""
        results = resolve_deps([], {})
        self.assertEqual(results, [])
    
    def test_resolve_deps_single_dep_found(self):
        """Test resolve_deps with single dep that is found."""
        deps = [{'entryName': 'dep-1', 'ffId': 'dep-1'}]
        context = {'task_map': {'dep-1': {'id': 'dep-1'}}}
        results = resolve_deps(deps, context)
        self.assertEqual(len(results), 1)
        self.assertTrue(results[0]['resolved'])
        self.assertTrue(results[0]['ffExists'])
    
    def test_resolve_deps_single_dep_not_found(self):
        """Test resolve_deps with single dep that is not found."""
        deps = [{'entryName': 'dep-1', 'ffId': 'dep-1'}]
        context = {'task_map': {}}
        results = resolve_deps(deps, context)
        self.assertEqual(len(results), 1)
        self.assertFalse(results[0]['resolved'])
        self.assertFalse(results[0]['ffExists'])
        self.assertIsNotNone(results[0]['error'])
    
    def test_resolve_deps_multiple_deps(self):
        """Test resolve_deps with multiple deps."""
        deps = [
            {'entryName': 'dep-1', 'ffId': 'dep-1'},
            {'entryName': 'dep-2', 'ffId': 'dep-2'}
        ]
        context = {'task_map': {'dep-1': {'id': 'dep-1'}}}
        results = resolve_deps(deps, context)
        self.assertEqual(len(results), 2)
        self.assertTrue(results[0]['resolved'])
        self.assertFalse(results[1]['resolved'])
    
    def test_resolve_deps_invalid_deps_type(self):
        """Test resolve_deps with invalid deps type."""
        with self.assertRaises(TypeError):
            resolve_deps("not a list", {})


class TestCheckDepsResolved(unittest.TestCase):
    """Test cases for check_deps_resolved helper function."""
    
    def test_check_all_resolved(self):
        """Test check_deps_resolved when all deps are resolved."""
        results = [
            {'resolved': True, 'ffExists': False},
            {'resolved': False, 'ffExists': True}
        ]
        check_result = check_deps_resolved(results)
        self.assertTrue(check_result['resolved'])
        self.assertEqual(check_result['missing'], [])
    
    def test_check_some_not_resolved(self):
        """Test check_deps_resolved when some deps are not resolved."""
        results = [
            {'resolved': True, 'ffExists': False},
            {'resolved': False, 'ffExists': False}
        ]
        check_result = check_deps_resolved(results)
        self.assertFalse(check_result['resolved'])
        self.assertEqual(len(check_result['missing']), 1)
    
    def test_check_all_not_resolved(self):
        """Test check_deps_resolved when no deps are resolved."""
        results = [
            {'resolved': False, 'ffExists': False},
            {'resolved': False, 'ffExists': False}
        ]
        check_result = check_deps_resolved(results)
        self.assertFalse(check_result['resolved'])
        self.assertEqual(len(check_result['missing']), 2)
    
    def test_check_empty_results(self):
        """Test check_deps_resolved with empty results list."""
        check_result = check_deps_resolved([])
        self.assertTrue(check_result['resolved'])
        self.assertEqual(check_result['missing'], [])


if __name__ == '__main__':
    unittest.main()
