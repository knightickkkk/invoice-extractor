const form = document.querySelector('#command-form');
const commandInput = document.querySelector('#command');
const fileInput = document.querySelector('#file');
const runButton = document.querySelector('#run');
const choices = document.querySelector('#choices');
const status = document.querySelector('#status');
const downloadStatus = document.querySelector('#download-status');
const filename = document.querySelector('#filename');
const json = document.querySelector('#json');
const jsonButton = document.querySelector('#download-json');
const pdfButton = document.querySelector('#download-pdf');
let demos = [];
let result = null;
let downloading = false;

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
}

async function extract(source, url, body) {
  runButton.disabled = fileInput.disabled = true;
  result = null;
  updateDownloads();
  json.hidden = true;
  downloadStatus.textContent = '';
  filename.textContent = 'Extracting ' + source + '…';
  showStatus('');

  try {
    const response = await requireSuccess(await fetch(url, { method: 'POST', body }));
    result = { filename: source, fields: await response.json() };
    filename.textContent = 'Processed ' + result.filename;
    json.textContent = JSON.stringify(result.fields, null, 2);
    json.hidden = false;
    showStatus('Extraction complete.');
  } catch (error) {
    filename.textContent = 'No result for ' + source;
    showStatus(error.message, true);
  } finally {
    runButton.disabled = fileInput.disabled = false;
    updateDownloads();
  }
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  const command = commandInput.value.trim().toLowerCase().replace(/\s+/g, ' ');
  if (command === 'list demos') {
    try {
      await loadDemos();
      showStatus('Available commands and filenames are listed above.');
    } catch (error) {
      showStatus(error.message, true);
    }
    return;
  }

  if (command === 'extract my upload') {
    const file = fileInput.files[0];
    if (!file) {
      showStatus('Choose a PDF first, then run the command again.', true);
      fileInput.focus();
      return;
    }
    const body = new FormData();
    body.append('file', file);
    await extract(file.name, '/api/extract', body);
    return;
  }

  const match = /^run demo (\d+)$/.exec(command);
  const demo = match && demos.find(entry => entry.id === Number(match[1]));
  if (demo) {
    await extract(demo.filename, `/api/demos/${demo.id}/extract`);
    return;
  }

  showChoices();
  showStatus(match ? 'That demo does not exist. Choose a listed demo.' : 'Choose one of the listed commands.', true);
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
loadDemos().catch(error => showStatus(error.message, true));
