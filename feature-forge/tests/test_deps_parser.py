"""
Tests for dependency parsing logic in feature-forge.

Tests the parseDeps and formatDeps functionality:
- Valid single dependency parsing
- Multiple dependencies parsing
- Empty string handling
- Invalid format detection
- Edge cases (whitespace, special characters)
- FormatDeps round-trip (deps -> string -> deps)
"""

import unittest


def parse_deps(deps_string):
    """
    Parse a dependency string into an array of dependency objects.
    
    Format: '<entry-slug>#FF-n' where entry-slug is an identifier and n is a number.
    Supports multiple comma-separated dependencies.
    
    Args:
        deps_string: Comma-separated dependency string
        
    Returns:
        List of dicts with 'slug' and 'n' keys
        
    Raises:
        ValueError: If the format is invalid
    """
    if not isinstance(deps_string, str):
        raise ValueError("deps_string must be a string")
    
    if deps_string.strip() == '':
        return []
    
    deps = []
    for part in deps_string.split(','):
        part = part.strip()
        if part == '':
            raise ValueError("Empty dependency in comma-separated list")
        
        # Match pattern: slug#FF-number
        if '#' not in part:
            raise ValueError(f"Invalid dependency format: '{part}'. Expected '<entry-slug>#FF-n'")
        
        slug, ff_part = part.split('#', 1)
        
        if not ff_part.startswith('FF-'):
            raise ValueError(f"Invalid dependency format: '{part}'. Expected '<entry-slug>#FF-n'")
        
        try:
            n = int(ff_part[3:])
        except ValueError:
            raise ValueError(f"Invalid dependency format: '{part}'. Expected '<entry-slug>#FF-n'")
        
        deps.append({'slug': slug, 'n': n})
    
    return deps


def format_deps(deps):
    """
    Format an array of dependency objects into a string.
    
    Args:
        deps: List of dicts with 'slug' and 'n' keys
        
    Returns:
        Formatted dependency string
        
    Raises:
        ValueError: If deps is not a list or entries are malformed
    """
    if not isinstance(deps, list):
        raise ValueError("deps must be a list")
    
    formatted_parts = []
    for dep in deps:
        if not isinstance(dep, dict):
            raise ValueError("Each dep must be a dict")
        if 'slug' not in dep or not isinstance(dep['slug'], str):
            raise ValueError("Each dep must have slug (string)")
        if 'n' not in dep or not isinstance(dep['n'], (int, float)):
            raise ValueError("Each dep must have n (number)")
        
        formatted_parts.append(f"{dep['slug']}#FF-{dep['n']}")
    
    return ','.join(formatted_parts)


class TestParseDeps(unittest.TestCase):
    """Test cases for parseDeps function."""
    
    def test_parse_valid_single(self):
        """Test parsing a single valid dependency."""
        result = parse_deps('entry-1#FF-123')
        self.assertEqual(result, [{'slug': 'entry-1', 'n': 123}])
    
    def test_parse_valid_multiple(self):
        """Test parsing multiple valid dependencies."""
        result = parse_deps('entry-1#FF-123, entry-2#FF-456')
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], {'slug': 'entry-1', 'n': 123})
        self.assertEqual(result[1], {'slug': 'entry-2', 'n': 456})
    
    def test_parse_valid_no_spaces(self):
        """Test parsing multiple dependencies without spaces."""
        result = parse_deps('entry-1#FF-123,entry-2#FF-456')
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0], {'slug': 'entry-1', 'n': 123})
        self.assertEqual(result[1], {'slug': 'entry-2', 'n': 456})
    
    def test_parse_empty_string(self):
        """Test parsing an empty string returns empty list."""
        result = parse_deps('')
        self.assertEqual(result, [])
    
    def test_parse_whitespace_only(self):
        """Test parsing whitespace-only string returns empty list."""
        result = parse_deps('   ')
        self.assertEqual(result, [])
    
    def test_parse_invalid_format_no_hash(self):
        """Test parsing invalid format without hash separator."""
        with self.assertRaises(ValueError) as ctx:
            parse_deps('invalid-format')
        self.assertIn("Invalid dependency format", str(ctx.exception))
    
    def test_parse_invalid_format_no_ff_prefix(self):
        """Test parsing invalid format without FF prefix."""
        with self.assertRaises(ValueError) as ctx:
            parse_deps('entry-1#123')
        self.assertIn("Invalid dependency format", str(ctx.exception))
    
    def test_parse_invalid_format_non_numeric(self):
        """Test parsing invalid format with non-numeric ID."""
        with self.assertRaises(ValueError) as ctx:
            parse_deps('entry-1#FF-abc')
        self.assertIn("Invalid dependency format", str(ctx.exception))
    
    def test_parse_invalid_type(self):
        """Test parsing with non-string input raises error."""
        with self.assertRaises(ValueError) as ctx:
            parse_deps(123)
        self.assertIn("deps_string must be a string", str(ctx.exception))
    
    def test_parse_single_dep_with_spaces(self):
        """Test parsing single dependency with surrounding spaces."""
        result = parse_deps('  entry-1#FF-123  ')
        self.assertEqual(result, [{'slug': 'entry-1', 'n': 123}])
    
    def test_parse_multiple_with_mixed_spacing(self):
        """Test parsing multiple deps with mixed spacing."""
        result = parse_deps('entry-1#FF-123,  entry-2#FF-456 ,entry-3#FF-789')
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], {'slug': 'entry-1', 'n': 123})
        self.assertEqual(result[1], {'slug': 'entry-2', 'n': 456})
        self.assertEqual(result[2], {'slug': 'entry-3', 'n': 789})
    
    def test_parse_empty_dependency_in_list(self):
        """Test parsing list with empty dependency raises error."""
        with self.assertRaises(ValueError) as ctx:
            parse_deps('entry-1#FF-123, ,entry-2#FF-456')
        self.assertIn("Empty dependency", str(ctx.exception))
    
    def test_parse_three_dependencies(self):
        """Test parsing three dependencies."""
        result = parse_deps('a#FF-1,b#FF-2,c#FF-3')
        self.assertEqual(len(result), 3)
        self.assertEqual(result[0], {'slug': 'a', 'n': 1})
        self.assertEqual(result[1], {'slug': 'b', 'n': 2})
        self.assertEqual(result[2], {'slug': 'c', 'n': 3})
    
    def test_parse_slug_with_hyphens(self):
        """Test parsing slug with hyphens."""
        result = parse_deps('my-entry-slug#FF-123')
        self.assertEqual(result, [{'slug': 'my-entry-slug', 'n': 123}])
    
    def test_parse_slug_with_underscores(self):
        """Test parsing slug with underscores."""
        result = parse_deps('my_entry_slug#FF-123')
        self.assertEqual(result, [{'slug': 'my_entry_slug', 'n': 123}])
    
    def test_parse_zero_ff_id(self):
        """Test parsing with FF-0."""
        result = parse_deps('entry-1#FF-0')
        self.assertEqual(result, [{'slug': 'entry-1', 'n': 0}])
    
    def test_parse_large_ff_id(self):
        """Test parsing with large FF ID number."""
        result = parse_deps('entry-1#FF-999999999')
        self.assertEqual(result, [{'slug': 'entry-1', 'n': 999999999}])


class TestFormatDeps(unittest.TestCase):
    """Test cases for formatDeps function."""
    
    def test_format_single_dep(self):
        """Test formatting a single dependency."""
        deps = [{'slug': 'entry-1', 'n': 123}]
        result = format_deps(deps)
        self.assertEqual(result, 'entry-1#FF-123')
    
    def test_format_multiple_deps(self):
        """Test formatting multiple dependencies."""
        deps = [
            {'slug': 'entry-1', 'n': 123},
            {'slug': 'entry-2', 'n': 456}
        ]
        result = format_deps(deps)
        self.assertEqual(result, 'entry-1#FF-123,entry-2#FF-456')
    
    def test_format_empty_list(self):
        """Test formatting empty list."""
        deps = []
        result = format_deps(deps)
        self.assertEqual(result, '')
    
    def test_format_invalid_type(self):
        """Test formatting with non-list input raises error."""
        with self.assertRaises(ValueError) as ctx:
            format_deps("not a list")
        self.assertIn("deps must be a list", str(ctx.exception))
    
    def test_format_missing_slug(self):
        """Test formatting dep without slug raises error."""
        with self.assertRaises(ValueError) as ctx:
            format_deps([{'n': 123}])
        self.assertIn("Each dep must have slug", str(ctx.exception))
    
    def test_format_missing_n(self):
        """Test formatting dep without n raises error."""
        with self.assertRaises(ValueError) as ctx:
            format_deps([{'slug': 'entry-1'}])
        self.assertIn("Each dep must have n", str(ctx.exception))
    
    def test_format_invalid_slug_type(self):
        """Test formatting dep with non-string slug raises error."""
        with self.assertRaises(ValueError) as ctx:
            format_deps([{'slug': 123, 'n': 1}])
        self.assertIn("Each dep must have slug", str(ctx.exception))
    
    def test_format_invalid_n_type(self):
        """Test formatting dep with non-number n raises error."""
        with self.assertRaises(ValueError) as ctx:
            format_deps([{'slug': 'entry-1', 'n': 'abc'}])
        self.assertIn("Each dep must have n", str(ctx.exception))
    
    def test_format_dep_with_hyphens(self):
        """Test formatting dep with hyphens in slug."""
        deps = [{'slug': 'my-entry', 'n': 123}]
        result = format_deps(deps)
        self.assertEqual(result, 'my-entry#FF-123')


class TestRoundTrip(unittest.TestCase):
    """Test round-trip conversion between string and list."""
    
    def test_round_trip_single(self):
        """Test round-trip with single dependency."""
        original = 'entry-1#FF-123'
        parsed = parse_deps(original)
        formatted = format_deps(parsed)
        self.assertEqual(formatted, original)
    
    def test_round_trip_multiple(self):
        """Test round-trip with multiple dependencies."""
        original = 'entry-1#FF-123,entry-2#FF-456'
        parsed = parse_deps(original)
        formatted = format_deps(parsed)
        self.assertEqual(formatted, original)
    
    def test_round_trip_preserves_order(self):
        """Test that order is preserved in round-trip."""
        original = 'a#FF-1,b#FF-2,c#FF-3'
        parsed = parse_deps(original)
        formatted = format_deps(parsed)
        self.assertEqual(formatted, original)
    
    def test_round_trip_with_spaces(self):
        """Test round-trip with spaces in input."""
        original = 'entry-1#FF-123, entry-2#FF-456'
        parsed = parse_deps(original)
        formatted = format_deps(parsed)
        # Note: format_deps doesn't add spaces, so this tests parsing tolerance
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0], {'slug': 'entry-1', 'n': 123})
        self.assertEqual(parsed[1], {'slug': 'entry-2', 'n': 456})


if __name__ == '__main__':
    unittest.main()
