const commandForm = document.querySelector('#command-form');
const uploadForm = document.querySelector('#upload-form');
const commandInput = document.querySelector('#command');
const fileInput = document.querySelector('#file');
const runButton = document.querySelector('#run');
const uploadButton = document.querySelector('#upload');
const choices = document.querySelector('#choices');
const sampleButtons = document.querySelector('#sample-buttons');
const sampleStatus = document.querySelector('#sample-status');
const commandStatus = document.querySelector('#command-status');
const status = document.querySelector('#status');
const downloadStatus = document.querySelector('#download-status');
const filename = document.querySelector('#filename');
const fields = document.querySelector('#fields');
const fieldValues = fields.querySelectorAll('dd');
const jsonButton = document.querySelector('#download-json');
const pdfButton = document.querySelector('#download-pdf');
let demos = [];
let result = null;
let downloading = false;
let extracting = false;

function extractDemo(demo) {
  return extract(demo.filename, `/api/demos/${demo.id}/extract`);
}

function updateExtractionControls() {
  fileInput.disabled = uploadButton.disabled = runButton.disabled = extracting;
  for (const button of sampleButtons.children) button.disabled = extracting;
}

function showChoices() {
  const commands = [
    'list demos',
    ...demos.map(demo => `run demo ${demo.id} — ${demo.filename}`),
    'extract my upload',
  ];
  choices.replaceChildren(...commands.map(command => {
    const item = document.createElement('li');
    item.textContent = command;
    return item;
  }));
}

function showStatus(message, error = false) {
  status.textContent = message;
  status.dataset.error = error;
}

function updateDownloads() {
  jsonButton.disabled = pdfButton.disabled = !result || downloading;
}

async function requireSuccess(response) {
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === 'string' ? error.detail : 'The request failed.');
  }
  return response;
}

async function loadDemos() {
  const response = await requireSuccess(await fetch('/api/demos'));
  demos = await response.json();
  showChoices();
  sampleButtons.replaceChildren(...demos.map(demo => {
    const button = document.createElement('button');
    button.type = 'button';
    const sampleNames = { 'demo-invoice.pdf': 'Cedar Office Supply', 'unseen-layout.pdf': 'Harbor Lantern Studio' };
    button.textContent = sampleNames[demo.filename] || demo.filename;
    button.setAttribute('aria-label', 'Extract sample: ' + button.textContent);
    button.addEventListener('click', () => extractDemo(demo));
    return button;
  }));
  sampleStatus.textContent = demos.length ? 'Select a sample to see its results immediately.' : 'No sample invoices are available.';
  updateExtractionControls();
}

async function extract(source, url, body) {
  if (extracting) return;
  extracting = true;
  updateExtractionControls();
  result = null;
  updateDownloads();
  fields.hidden = true;
  for (const value of fieldValues) value.textContent = '';
  downloadStatus.textContent = '';
  commandStatus.textContent = '';
  filename.textContent = source;
  showStatus('Extracting invoice…');

  try {
    const response = await requireSuccess(await fetch(url, { method: 'POST', body }));
    result = { filename: source, fields: await response.json() };
    for (const value of fieldValues) {
      value.textContent = result.fields[value.id] ?? 'Not found';
    }
    fields.hidden = false;
    showStatus('Extraction complete.');
    if (window.matchMedia('(max-width: 48rem)').matches) {
      document.querySelector('#result-heading').focus();
    }
  } catch (error) {
    showStatus(error.message, true);
  } finally {
    extracting = false;
    updateExtractionControls();
    updateDownloads();
  }
}

fileInput.addEventListener('change', () => {
  const file = fileInput.files[0];
  document.querySelector('#selected').textContent = file ? file.name : '';
  document.querySelector('#picker-label').textContent = file ? 'Change PDF' : 'Choose a PDF';
  uploadButton.hidden = !file;
});

function extractUpload() {
  const file = fileInput.files[0];
  if (!file) {
    showStatus('Choose a PDF first.', true);
    fileInput.focus();
    return;
  }
  const body = new FormData();
  body.append('file', file);
  return extract(file.name, '/api/extract', body);
}

uploadForm.addEventListener('submit', event => {
  event.preventDefault();
  extractUpload();
});

commandForm.addEventListener('submit', async event => {
  event.preventDefault();
  commandStatus.textContent = '';
  const command = commandInput.value.trim().toLowerCase().replace(/\s+/g, ' ');
  if (command === 'list demos') {
    try {
      await loadDemos();
      commandStatus.textContent = 'Available commands and filenames are listed above.';
    } catch (error) {
      commandStatus.textContent = error.message;
    }
    return;
  }

  if (command === 'extract my upload') {
    await extractUpload();
    return;
  }

  const match = /^run demo (\d+)$/.exec(command);
  const demo = match && demos.find(entry => entry.id === Number(match[1]));
  if (demo) {
    await extractDemo(demo);
    return;
  }

  showChoices();
  commandStatus.textContent = match ? 'That demo does not exist. Choose a listed demo.' : 'Choose one of the listed commands.';
});

async function download(format) {
  if (!result || downloading) return;
  downloading = true;
  updateDownloads();
  downloadStatus.textContent = '';
  try {
    const response = await requireSuccess(await fetch('/api/download/' + format, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(result),
    }));
    const url = URL.createObjectURL(await response.blob());
    const link = document.createElement('a');
    link.href = url;
    link.download = 'invoice-result.' + format;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    downloadStatus.textContent = error.message;
  } finally {
    downloading = false;
    updateDownloads();
  }
}

jsonButton.addEventListener('click', () => download('json'));
pdfButton.addEventListener('click', () => download('pdf'));
showChoices();
loadDemos().catch(error => {
  sampleStatus.textContent = error.message;
});
