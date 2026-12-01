import {button, element, evidenceLink} from './dom.js';

const evidenceLabels = {session: 'Сессия', map: 'Карта', artifact: 'Артефакт'};
const submissionLabels = {
  unreviewed: 'Ожидает проверки',
  stale: 'Относится к прежней версии задачи',
  rework: 'Отправлен на доработку',
};

/** Render the task-owned continuation summary with normal links and a keyboard-accessible chat jump. */
export function createTaskResumeCard(card, {openChats} = {}) {
  const section = element('section', null, 'task-resume-card');
  section.setAttribute('aria-label', 'Продолжить работу');
  section.append(element('h3', 'Продолжить работу'));

  const confirmed = card.lastConfirmed;
  section.append(element('strong', confirmed?.state === 'historical'
    ? 'Последний подтверждённый результат · прежняя версия' : 'Последний подтверждённый результат'));
  section.append(element('p', confirmed?.summary || 'Подтверждённый результат пока отсутствует.'));
  if (card.submitted) {
    const submission = element('p');
    submission.append(element('strong', submissionLabels[card.submitted.state]),
      document.createTextNode(` · ${card.submitted.summary}`));
    section.append(submission);
  }
  section.append(element('strong', 'Следующий шаг'),
    element('p', card.nextAction || 'Следующий шаг ещё не указан.'));

  const links = element('ul', null, 'task-resume-links');
  for (const reference of card.links || []) {
    const label = evidenceLabels[reference.role];
    if (!label) continue;
    const link = evidenceLink({url: reference.url, title: reference.title ? `${label} · ${reference.title}` : label});
    if (!link) continue;
    const row = element('li');
    row.append(link);
    links.append(row);
  }
  if (openChats) {
    const row = element('li');
    row.append(button('Связанные чаты', openChats));
    links.append(row);
  }
  if (links.children.length) section.append(links);

  const memory = element('details', null, 'task-resume-memory');
  memory.append(element('summary', 'Ключ контекста AgMemory'), element('code', card.memoryTaskKey));
  section.append(memory);
  return section;
}
