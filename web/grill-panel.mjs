// Grill panel model selector: fetches /api/settings/claude and populates the
// #gmodel select with Automatic, Claude <model> entries (one per modelChoices
// entry), and Local. Exports a render() function that takes the select element.

async function fetchClaudeSettings() {
  try {
    const res = await fetch('/api/settings/claude');
    if (!res.ok) return { model: null, modelChoices: [] };
    return await res.json();
  } catch {
    return { model: null, modelChoices: [] };
  }
}

export async function render(selectEl) {
  if (!selectEl) return null;
  const settings = await fetchClaudeSettings();
  const { model: currentModel, modelChoices = [] } = settings;
  
  selectEl.innerHTML = '';
  
  // Automatic option
  const autoOpt = document.createElement('option');
  autoOpt.value = '';
  autoOpt.textContent = 'Automatic';
  selectEl.appendChild(autoOpt);
  
  // Claude model options
  for (const modelName of modelChoices) {
    const opt = document.createElement('option');
    opt.value = `claude:${modelName}`;
    opt.textContent = `Claude ${modelName}`;
    if (currentModel === modelName) {
      opt.selected = true;
    }
    selectEl.appendChild(opt);
  }
  
  // Local option
  const localOpt = document.createElement('option');
  localOpt.value = 'local';
  localOpt.textContent = 'Local';
  if (!currentModel) {
    localOpt.selected = true;
  }
  selectEl.appendChild(localOpt);
  
  return selectEl;
}
