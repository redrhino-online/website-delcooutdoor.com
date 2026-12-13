/* Delco Outdoor: navigation and local project qualification preview. */
(() => {
  'use strict';

  const menuButton = document.querySelector('[data-menu-toggle]');
  const navigation = document.querySelector('[data-navigation]');
  const mobileQuery = window.matchMedia('(max-width: 840px)');

  if (menuButton && navigation) {
    const closeMenu = (returnFocus = false) => {
      menuButton.setAttribute('aria-expanded', 'false');
      navigation.classList.remove('is-open');
      if (returnFocus) menuButton.focus();
    };

    menuButton.addEventListener('click', () => {
      const willOpen = menuButton.getAttribute('aria-expanded') !== 'true';
      menuButton.setAttribute('aria-expanded', String(willOpen));
      navigation.classList.toggle('is-open', willOpen);
      if (willOpen) navigation.querySelector('a')?.focus();
    });

    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && menuButton.getAttribute('aria-expanded') === 'true') {
        closeMenu(true);
      }
    });

    document.addEventListener('click', (event) => {
      if (menuButton.getAttribute('aria-expanded') === 'true' &&
          !navigation.contains(event.target) && !menuButton.contains(event.target)) {
        closeMenu();
      }
    });

    navigation.addEventListener('click', (event) => {
      if (event.target.closest('a') && mobileQuery.matches) closeMenu();
    });

    mobileQuery.addEventListener('change', (event) => {
      if (!event.matches) closeMenu();
    });
  }

  document.documentElement.classList.replace('no-js', 'js');

  const form = document.querySelector('[data-estimate-form]');
  if (!form) return;

  const submit = form.querySelector('[data-submit]');
  const submitLabel = form.querySelector('[data-submit-label]');
  const preview = document.querySelector('[data-preview]');
  const errorBox = document.querySelector('[data-form-error]');
  const startup = document.querySelector('[data-form-startup]');
  const outcome = document.querySelector('[data-form-outcome]');
  const requiredPreviewFields = ['service', 'budget', 'timeline', 'owner'];
  let submitting = false;

  const planningPriority = (data) => {
    if (data.get('owner') === 'no' || data.get('timeline') === 'exploring') {
      return {
        label: 'Early exploration',
        copy: 'A time for observation and ideas. Your answers can help frame future research; no contractor action is implied.'
      };
    }
    if (data.get('owner') === 'yes' && ['as-soon-as-possible', '1-3-months'].includes(data.get('timeline'))) {
      return {
        label: 'Near-term planning',
        copy: 'Your answers suggest a near-term planning horizon. This is not an availability or service commitment.'
      };
    }
    return {
      label: 'Thoughtful preparation',
      copy: 'Your answers suggest time to develop the brief, establish priorities, and research site-specific considerations.'
    };
  };

  const updatePreview = () => {
    const data = new FormData(form);
    if (!requiredPreviewFields.every((field) => Boolean(data.get(field)))) {
      preview.innerHTML = '<p class="preview-placeholder">Complete the project area, budget, timing, and ownership questions to see an indicative planning priority.</p>';
      return;
    }
    const priority = planningPriority(data);
    preview.replaceChildren();
    const details = document.createElement('dl');
    details.className = 'preview-details';
    const selectedText = (name) => {
      const select = form.elements[name];
      return select.options[select.selectedIndex]?.text || 'Not selected';
    };
    const rows = [
      ['Service', selectedText('service')],
      ['Budget', selectedText('budget')],
      ['Location', data.get('zip') || 'Not provided'],
      ['Timeline', selectedText('timeline')],
      ['Property owner', data.get('owner') === 'yes' ? 'Yes' : 'No'],
    ];
    rows.forEach(([name, value]) => {
      const row = document.createElement('div');
      const term = document.createElement('dt');
      const definition = document.createElement('dd');
      term.textContent = name;
      definition.textContent = value;
      row.append(term, definition);
      details.append(row);
    });
    const label = document.createElement('span');
    label.className = 'priority-label';
    label.textContent = priority.label;
    const copy = document.createElement('p');
    copy.className = 'priority-copy';
    copy.textContent = priority.copy;
    preview.append(details, label, copy);
  };

  const showMessage = (element, title, message) => {
    element.replaceChildren();
    const strong = document.createElement('strong');
    strong.textContent = title;
    const text = document.createTextNode(message);
    element.append(strong, text);
    element.hidden = false;
    element.focus();
  };

  const hideMessages = () => {
    errorBox.hidden = true;
    outcome.hidden = true;
  };

  try {
    requiredPreviewFields.forEach((fieldName) => {
      form.querySelectorAll(`[name="${fieldName}"]`).forEach((field) => {
        field.addEventListener('change', updatePreview);
      });
    });
    form.elements.zip.addEventListener('input', updatePreview);
    startup.hidden = true;
    submit.disabled = false;
  } catch (error) {
    submit.disabled = true;
    showMessage(errorBox, 'The local preview could not start.', ' Your inquiry has not been saved or sent. Reload the page or try another browser.');
    return;
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submitting) return;
    hideMessages();

    if (!form.checkValidity()) {
      form.reportValidity();
      return;
    }

    const data = new FormData(form);
    const payload = {
      name: data.get('name').trim(),
      email: data.get('email').trim(),
      phone: data.get('phone').trim(),
      description: data.get('description').trim(),
      service: data.get('service'),
      budget: data.get('budget'),
      zip: data.get('zip').trim(),
      timeline: data.get('timeline'),
      owner: data.get('owner'),
      consent: data.get('consent') === 'yes'
    };

    submitting = true;
    submit.disabled = true;
    form.setAttribute('aria-busy', 'true');
    submitLabel.textContent = 'Saving locally…';

    try {
      const response = await fetch('/api/leads', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
        body: JSON.stringify(payload)
      });
      const result = await response.json().catch(() => null);
      if (!response.ok || !result || result.ok === false || result.success === false) {
        const reason = result && (result.message || result.error);
        throw new Error(typeof reason === 'string' ? reason : `The local endpoint returned status ${response.status}.`);
      }

      form.reset();
      updatePreview();
      const reference = result.id || result.reference;
      showMessage(
        outcome,
        'Your inquiry is saved locally.',
        ` It has not been sent to a contractor.${reference ? ` Local reference: ${reference}.` : ''}`
      );
    } catch (error) {
      showMessage(
        errorBox,
        'Your inquiry was not saved.',
        ` ${error.message || 'The local endpoint could not be reached.'} Nothing has been sent to a contractor. Please try again.`
      );
    } finally {
      submitting = false;
      submit.disabled = false;
      form.removeAttribute('aria-busy');
      submitLabel.textContent = 'Save my local inquiry';
    }
  });
})();
