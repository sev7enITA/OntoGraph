// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
(() => {
  const badges = document.querySelector('[data-quality-badges]');
  if (!badges) return;

  const dashboard = 'https://sonarcloud.io/dashboard?id=sev7enITA_OntoGraph';
  const endpoint = 'https://sonarcloud.io/api/project_badges/measure?project=sev7enITA_OntoGraph';
  const chinese = document.documentElement.lang === 'zh-Hans';
  const metrics = [
    ['coverage', 'Python engine coverage', 'Python 引擎测试覆盖率'],
    ['security_rating', 'Security rating', '安全性评级'],
    ['reliability_rating', 'Reliability rating', '可靠性评级'],
    ['sqale_rating', 'Maintainability rating', '可维护性评级'],
    ['duplicated_lines_density', 'Duplicated lines across the project', '项目重复行比例'],
    ['software_quality_security_issues', 'Security issues', '安全性问题数'],
    ['software_quality_reliability_issues', 'Reliability issues', '可靠性问题数'],
    ['software_quality_maintainability_issues', 'Maintainability issues', '可维护性问题数'],
    ['vulnerabilities', 'Vulnerabilities', '漏洞数'],
    ['bugs', 'Bugs', '缺陷数'],
    ['code_smells', 'Code smells', '代码异味数'],
    ['sqale_index', 'Technical debt', '技术债务'],
    ['ncloc', 'Lines of code', '代码行数'],
  ];

  function addBadge(href, imageUrl, alt, height) {
    const link = document.createElement('a');
    link.href = href;
    const image = document.createElement('img');
    image.src = imageUrl;
    image.alt = alt;
    image.height = height;
    image.loading = 'lazy';
    image.referrerPolicy = 'no-referrer';
    link.append(image);
    badges.append(link);
  }
  for (const [metric, english, simplifiedChinese] of metrics) {
    const details = `https://sonarcloud.io/component_measures?id=sev7enITA_OntoGraph&metric=${metric}`;
    addBadge(details, `${endpoint}&metric=${metric}`, chinese ? simplifiedChinese : english, 20);
  }
  addBadge(dashboard, 'https://sonarcloud.io/images/project_badges/sonarcloud-orange.svg',
    chinese ? '由 SonarQube Cloud 扫描' : 'Scanned on SonarQube Cloud', 20);
})();
