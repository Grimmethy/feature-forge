// Inserts a line break before each known label that is not already at the
// start of a line. Changes no other characters.

function escapeRegExp(text) {
  return text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

export function normaliseProposalLabels(body, labels) {
  if (typeof body !== 'string') {
    throw new TypeError('normaliseProposalLabels: body must be a string');
  }
  const known = (Array.isArray(labels) ? labels : [])
    .filter((label) => typeof label === 'string' && label.length > 0);
  if (known.length === 0) {
    return body;
  }
  // Longest labels first so a longer label wins over a shorter prefix of it.
  const alternatives = [...new Set(known)]
    .sort((a, b) => b.length - a.length)
    .map(escapeRegExp)
    .join('|');
  const pattern = new RegExp(alternatives, 'g');
  return body.replace(pattern, (match, offset) => {
    const previous = offset > 0 ? body[offset - 1] : '\n';
    if (previous === '\n' || previous === '\r') {
      return match;
    }
    return '\n' + match;
  });
}
