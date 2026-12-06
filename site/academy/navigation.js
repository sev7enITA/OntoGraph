// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
(() => {
  const fallback = document.querySelector('[data-academy-navigation]');
  if (!fallback) return;

  const labels = {
    en: ['Main navigation', 'Menu', 'Studio', 'The Theory', 'Apply It', 'Work With Us', 'Company'],
    it: ['Navigazione principale', 'Menu', 'Studio', 'Teoria', 'Applicazioni', 'Collabora', 'Progetto'],
    'zh-Hans': ['主导航', '菜单', '工作台', '理论', '实践', '合作', '项目'],
  };
  const language = document.documentElement.lang;
  const [navigationLabel, menuLabel, studioLabel, ...sectionLabels] = labels[language] ?? labels.en;
  const prefix = language === 'zh-Hans' ? '/zh' : '';
  const studio = `${prefix}/visual-studio/`;
  const academy = language === 'it' ? '/academy/it/' : `${prefix}/academy/`;
  const sitemap = fallback.getAttribute('href');
  const sections = ['theory', 'apply', 'work', 'company'];

  const navigation = document.createElement('nav');
  navigation.setAttribute('aria-label', navigationLabel);
  function addLink(href, label) {
    const link = document.createElement('a');
    link.href = href;
    link.textContent = label;
    navigation.append(link);
    return link;
  }
  addLink(studio, studioLabel);
  addLink(academy, 'Academy').setAttribute('aria-current', 'location');
  sections.forEach((section, index) => {
    addLink(`${sitemap}?view=taxonomy&entity=${section}`, sectionLabels[index]);
  });
  addLink(sitemap, fallback.textContent);

  const mobile = document.createElement('details');
  mobile.className = 'site-menu';
  const summary = document.createElement('summary');
  summary.textContent = menuLabel;
  mobile.append(summary, navigation.cloneNode(true));
  navigation.className = 'site-primary';
  fallback.replaceWith(navigation, mobile);
})();
