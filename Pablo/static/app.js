const pretty = (data) => JSON.stringify(data, null, 2);
const state = { answerKey: {}, sources: [] };

const escapeHtml = (value = '') => String(value)
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;')
  .replaceAll('"', '&quot;')
  .replaceAll("'", '&#39;');

function sourceDescription(sourceId) {
  const source = state.sources.find((item) => item.source_id === sourceId);
  return source
    ? `${source.filename} (${source.subject} • Grade ${source.grade} • ${source.topic})`
    : 'All matching sources';
}

function renderSummary(elementId, lines, emptyMessage) {
  const content = (lines || []).filter(Boolean);
  document.getElementById(elementId).innerHTML = content.length
    ? content.map((line, index) => `<p class="${index === 0 ? 'summary-lead' : 'muted'}">${escapeHtml(line)}</p>`).join('')
    : `<p class="summary-lead">${escapeHtml(emptyMessage)}</p>`;
}

function renderGeneratedPreview(questions) {
  if (!questions.length) return 'No generated questions returned.';
  return ['Generated question preview', '==========================', '', ...questions.map((item, index) => [
    `${index + 1}. [${item.difficulty} • ${item.type}] ${item.question}`,
    `   source chunk: ${item.source_chunk_id}`,
  ].join('\n'))].join('\n\n');
}

function renderAnswerDetails(result, selectedAnswer) {
  return [
    `Student: ${result.student_id}`,
    `Question ID: ${result.question_id}`,
    `Your answer: ${selectedAnswer}`,
    `Correct answer: ${result.correct_answer}`,
    `Result: ${result.is_correct ? 'Correct' : 'Incorrect'}`,
    `Difficulty: ${result.previous_difficulty} -> ${result.next_difficulty}`,
    '',
    pretty(result),
  ].join('\n');
}

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || `Request failed: ${response.status}`);
  }
  return data;
}

const createChips = (data = {}) => {
  const entries = Object.entries(data);
  if (!entries.length) return '<p class="muted">No data yet.</p>';
  return entries.map(([label, value]) => `<span class="chip"><strong>${value}</strong>${label}</span>`).join('');
};

async function loadStats() {
  const stats = await api('/dashboard/stats');
  document.getElementById('stat-sources').textContent = stats.total_sources;
  document.getElementById('stat-chunks').textContent = stats.total_chunks;
  document.getElementById('stat-questions').textContent = stats.total_questions;
  document.getElementById('stat-students').textContent = stats.total_students;
  document.getElementById('stat-answers').textContent = stats.total_answers;
  document.getElementById('subject-distribution').innerHTML = createChips(stats.subject_distribution);
  document.getElementById('topic-distribution').innerHTML = createChips(stats.topic_distribution);
  document.getElementById('type-distribution').innerHTML = createChips(stats.question_type_distribution);
  document.getElementById('difficulty-distribution').innerHTML = createChips(stats.difficulty_distribution);
}

async function loadSources(selectId = '') {
  const sourceSelect = document.getElementById('source-select');
  const generateSelect = document.getElementById('generate-source-select');
  const previousSourceId = selectId || sourceSelect.value;
  const previousGenerateId = generateSelect.value;
  state.sources = await api('/sources');
  const options = ['<option value="">Select a source</option>']
    .concat(state.sources.map((source) => `<option value="${source.source_id}">${source.subject} • Grade ${source.grade} • ${source.topic}</option>`))
    .join('');
  sourceSelect.innerHTML = options;
  generateSelect.innerHTML = '<option value="">All sources</option>' + state.sources.map((source) => `<option value="${source.source_id}">${source.filename}</option>`).join('');

  const availableIds = new Set(state.sources.map((source) => source.source_id));
  const activeSourceId = availableIds.has(previousSourceId)
    ? previousSourceId
    : (state.sources[0]?.source_id || '');
  const activeGenerateId = selectId && availableIds.has(selectId)
    ? selectId
    : (availableIds.has(previousGenerateId) ? previousGenerateId : '');

  sourceSelect.value = activeSourceId;
  generateSelect.value = activeGenerateId;
  await loadSourceDetails(activeSourceId);
}

async function loadSourceDetails(sourceId) {
  if (!sourceId) {
    document.getElementById('source-summary').innerHTML = '<p class="muted">No source selected.</p>';
    document.getElementById('source-chunks').innerHTML = '';
    return;
  }
  const source = await api(`/sources/${sourceId}/details`);
  document.getElementById('source-summary').innerHTML = `
    <div class="chip-row">
      <span class="chip"><strong>${source.subject}</strong>subject</span>
      <span class="chip"><strong>${source.topic}</strong>topic</span>
      <span class="chip"><strong>${source.chunk_count}</strong>chunks</span>
      <span class="chip"><strong>${source.question_count}</strong>questions</span>
    </div>
    <p class="muted">${source.filename}</p>
  `;
  document.getElementById('source-chunks').innerHTML = source.chunks.map((chunk) => `
    <article class="list-card">
      <div class="list-card-head"><strong>${chunk.chunk_id}</strong><span>${chunk.question_count} questions</span></div>
      <p>${chunk.text_preview}</p>
    </article>
  `).join('');
}

async function loadStudentDashboard(studentId) {
  const dashboard = await api(`/students/${studentId}/dashboard`);
  const profile = dashboard.profile;
  document.getElementById('student-profile').innerHTML = profile ? `
    <div class="chip-row">
      <span class="chip"><strong>${profile.student_id}</strong>student</span>
      <span class="chip"><strong>${profile.current_difficulty}</strong>current difficulty</span>
      <span class="chip"><strong>${profile.correct_streak}</strong>correct streak</span>
      <span class="chip"><strong>${profile.incorrect_streak}</strong>incorrect streak</span>
    </div>
    <p class="muted">Last topic: ${profile.last_topic || 'Not available yet'}</p>
  ` : '<p class="muted">No student profile yet. Answer a quiz to create one.</p>';

  const rec = dashboard.recommendation;
  document.getElementById('student-recommendation').innerHTML = `
    <article class="recommendation">
      <h3>Recommended next practice</h3>
      <p><strong>${rec.recommended_topic || 'Any available topic'}</strong> • ${rec.recommended_difficulty}</p>
      <p class="muted">${rec.reason}</p>
    </article>
  `;

  document.getElementById('topic-progress').innerHTML = dashboard.topic_progress.length
    ? dashboard.topic_progress.map((item) => `
        <article class="list-card">
          <div class="list-card-head"><strong>${item.topic}</strong><span>${item.recommended_difficulty}</span></div>
          <div class="progress"><div style="width:${item.mastery_score}%"></div></div>
          <p class="muted">${item.subject} • mastery ${item.mastery_score}/100 • accuracy ${item.accuracy}% • ${item.attempts} attempts</p>
        </article>
      `).join('')
    : '<p class="muted">No mastery data yet.</p>';

  document.getElementById('answer-history').innerHTML = dashboard.recent_history.length
    ? dashboard.recent_history.map((item) => `
        <article class="list-card ${item.is_correct ? 'correct' : 'incorrect'}">
          <div class="list-card-head"><strong>${item.topic}</strong><span>${item.is_correct ? 'Correct' : 'Incorrect'}</span></div>
          <p>${item.question}</p>
          <p class="muted">Selected: ${item.selected_answer} • Correct: ${item.correct_answer}</p>
        </article>
      `).join('')
    : '<p class="muted">No answer history yet.</p>';
}

function renderQuiz(questions, studentId) {
  const root = document.getElementById('quiz-list');
  root.innerHTML = questions.length ? '' : '<p class="muted">No quiz questions available for the selected filters.</p>';
  questions.forEach((q, index) => {
    const card = document.createElement('article');
    card.className = 'question';
    card.innerHTML = `
      <div class="list-card-head"><strong>Q${index + 1} • ${q.type}</strong><span>${q.difficulty}</span></div>
      <p>${q.question}</p>
      <p class="muted">Source chunk: ${q.source_chunk_id}</p>
      <p class="muted">Choose one answer below to submit this question immediately.</p>
      ${q.explanation ? `<p class="muted">${q.explanation}</p>` : ''}
    `;

    if (q.type === 'MCQ' || q.type === 'TRUE_FALSE') {
      const actions = document.createElement('div');
      actions.className = 'action-row';
      (q.options || []).forEach((option) => {
        const btn = document.createElement('button');
        btn.textContent = option;
        btn.addEventListener('click', () => submitAnswer(studentId, q.question_id, option));
        actions.appendChild(btn);
      });
      card.appendChild(actions);
    } else {
      const wrap = document.createElement('div');
      wrap.className = 'action-row';
      const input = document.createElement('input');
      input.placeholder = 'Type your answer, then click Submit';
      const btn = document.createElement('button');
      btn.textContent = 'Submit';
      btn.addEventListener('click', () => submitAnswer(studentId, q.question_id, input.value));
      wrap.append(input, btn);
      card.appendChild(wrap);
    }
    root.appendChild(card);
  });
}

async function submitAnswer(studentId, questionId, selectedAnswer) {
  try {
    const result = await api('/submit-answer', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ student_id: studentId, question_id: questionId, selected_answer: selectedAnswer }),
    });
    renderSummary('answer-summary', [
      `Submission recorded for student ${studentId}.`,
      `Outcome: ${result.is_correct ? 'Correct' : `Incorrect • correct answer: ${result.correct_answer}`}`,
      `Difficulty updated: ${result.previous_difficulty} -> ${result.next_difficulty}.`,
      `Recommended next action: use Load adaptive quiz to continue from ${result.next_difficulty}, or Load fixed quiz to choose a level manually.`,
    ], 'Step 3: answer a question to see the result, the difficulty change, and the recommended next action.');
    document.getElementById('student-output').textContent = renderAnswerDetails(result, selectedAnswer);
    document.getElementById('dashboard-student-id').value = studentId;
    await Promise.all([loadStats(), loadStudentDashboard(studentId)]);
  } catch (error) {
    renderSummary('answer-summary', [
      `We could not submit question ${questionId}.`,
      `Error: ${error.message}`,
    ], 'Step 3: answer a question to see the result, the difficulty change, and the recommended next action.');
    document.getElementById('student-output').textContent = error.message;
  }
}

document.getElementById('seed-btn').addEventListener('click', async () => {
  try {
    const data = await api('/seed-samples', { method: 'POST' });
    document.getElementById('ingest-output').textContent = pretty(data);
    await Promise.all([loadStats(), loadSources()]);
  } catch (error) {
    document.getElementById('ingest-output').textContent = error.message;
  }
});

document.getElementById('refresh-dashboard-btn').addEventListener('click', async () => {
  await loadStats();
  await loadSources(document.getElementById('source-select').value);
  const studentId = document.getElementById('dashboard-student-id').value;
  if (studentId) await loadStudentDashboard(studentId);
});

document.getElementById('source-select').addEventListener('change', async (event) => {
  await loadSourceDetails(event.target.value);
});

document.getElementById('generate-source-select').addEventListener('change', async (event) => {
  const sourceId = event.target.value;
  if (sourceId) {
    document.getElementById('source-select').value = sourceId;
    await loadSourceDetails(sourceId);
  }
  const source = state.sources.find((item) => item.source_id === sourceId);
  if (!source) return;
  const form = document.getElementById('generate-form');
  const topicInput = form.querySelector('input[name="topic"]');
  const subjectInput = form.querySelector('input[name="subject"]');
  if (!String(topicInput.value || '').trim()) topicInput.value = source.topic;
  if (!String(subjectInput.value || '').trim()) subjectInput.value = source.subject;
});

document.getElementById('ingest-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const formData = new FormData(event.target);
  if (!String(formData.get('grade') || '').trim()) {
    formData.delete('grade');
  }
  try {
    const data = await api('/ingest', { method: 'POST', body: formData });
    document.getElementById('ingest-output').textContent = pretty(data);
    await Promise.all([loadStats(), loadSources(data.source_id)]);
    event.target.reset();
  } catch (error) {
    document.getElementById('ingest-output').textContent = error.message;
  }
});

document.getElementById('generate-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const mode = event.submitter?.dataset.generateMode || 'reuse';
  const payload = Object.fromEntries(form.entries());
  payload.questions_per_chunk = Number(payload.questions_per_chunk || 3);
  payload.max_chunks = Number(payload.max_chunks || 10);
  payload.force_regenerate = mode === 'fresh';
  Object.keys(payload).forEach((key) => payload[key] === '' && delete payload[key]);
  try {
    const data = await api('/generate-quiz', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    state.answerKey = Object.fromEntries(data.map((item) => [item.question_id, item.answer]));
    renderSummary('generate-summary', [
      `Question set ready: ${data.length} question(s).`,
      `Source scope: ${payload.source_id ? sourceDescription(payload.source_id) : 'All matching sources'}`,
      `Settings: topic ${payload.topic || 'any'} • subject ${payload.subject || 'any'} • difficulty ${payload.difficulty}`,
      payload.force_regenerate
        ? 'Mode: fresh generation. A new question set was requested from the matching content.'
        : 'Mode: reuse stored. Existing generated questions were reused when available.',
      'Recommended next action: use Load fixed quiz for stable testing, or Load adaptive quiz for student-driven progression.',
    ], 'Step 1: choose a source or filters, then decide whether to reuse stored questions or create a fresh set.');
    document.getElementById('generate-output').textContent = renderGeneratedPreview(data);
    await Promise.all([loadStats(), loadSources(payload.source_id || '')]);
  } catch (error) {
    renderSummary('generate-summary', [
      `We could not create a question set for ${payload.source_id ? sourceDescription(payload.source_id) : 'the current source scope'}.`,
      `Requested settings: topic ${payload.topic || 'any'} • subject ${payload.subject || 'any'} • difficulty ${payload.difficulty}`,
      `Mode: ${payload.force_regenerate ? 'fresh generation' : 'reuse stored'}`,
      `Error: ${error.message}`,
    ], 'Step 1: choose a source or filters, then decide whether to reuse stored questions or create a fresh set.');
    document.getElementById('generate-output').textContent = error.message;
  }
});

document.getElementById('fetch-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = new FormData(event.target);
  const mode = event.submitter?.dataset.quizMode || 'fixed';
  const studentId = form.get('student_id');
  const requestedTopic = String(form.get('topic') || '').trim();
  const requestedSubject = String(form.get('subject') || '').trim();
  const requestedDifficulty = String(form.get('difficulty') || '').trim();

  if (mode === 'fixed' && !requestedDifficulty) {
    renderSummary('quiz-summary', [
      `Fixed quiz mode needs a difficulty for student ${studentId}.`,
      'Choose easy, medium, or hard, then click Load fixed quiz again.',
    ], 'Step 2: choose fixed mode for predictable testing or adaptive mode for student-driven progression.');
    document.getElementById('quiz-list').innerHTML = '<p class="muted">Select a fixed difficulty before loading a fixed quiz.</p>';
    return;
  }

  document.getElementById('dashboard-student-id').value = studentId;
  const params = new URLSearchParams();
  for (const [key, value] of form.entries()) {
    if (key === 'difficulty' && mode === 'adaptive') continue;
    if (value) params.set(key, value);
  }
  try {
    const questions = await api(`/quiz?${params.toString()}`);
    renderQuiz(questions, studentId);
    renderSummary('quiz-summary', [
      `Quiz ready for student ${studentId}: ${questions.length} question(s) loaded.`,
      `Filters used: topic ${requestedTopic || 'any / recommended'} • subject ${requestedSubject || 'any'}`,
      mode === 'fixed'
        ? `Mode: fixed difficulty ${requestedDifficulty}.`
        : 'Mode: adaptive. Difficulty came from the student profile/recommendation, not from the dropdown.',
      questions.length
        ? 'Question order is stable for the same filters, so repeated loads are easier to compare.'
        : 'No questions matched the current filters. Try generating questions first or clearing some filters.',
    ], 'Step 2: choose fixed mode for predictable testing or adaptive mode for student-driven progression.');
    await loadStudentDashboard(studentId);
  } catch (error) {
    renderSummary('quiz-summary', [
      `We could not load a quiz for student ${studentId}.`,
      `Requested setup: topic ${requestedTopic || 'any / recommended'} • subject ${requestedSubject || 'any'} • ${mode === 'fixed' ? `difficulty ${requestedDifficulty}` : 'adaptive mode'}`,
      `Error: ${error.message}`,
    ], 'Step 2: choose fixed mode for predictable testing or adaptive mode for student-driven progression.');
    document.getElementById('quiz-list').innerHTML = `<p class="muted">${error.message}</p>`;
  }
});

document.getElementById('student-dashboard-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  await loadStudentDashboard(document.getElementById('dashboard-student-id').value);
});

async function boot() {
  try {
    await Promise.all([loadStats(), loadSources(), loadStudentDashboard('S001')]);
  } catch (error) {
    document.getElementById('student-output').textContent = error.message;
  }
}

boot();
