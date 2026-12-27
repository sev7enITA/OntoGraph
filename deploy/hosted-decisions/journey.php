<?php
// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
declare(strict_types=1);

function studioPersonalCase(mixed $id): bool {
    return is_string($id) && preg_match('/^case-[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/D', $id) === 1;
}

function studioJourneyCase(string $workspace): ?string {
    $cases = ['personal-library', 'department-wbs', 'copilot-glossary', 'policy-change'];
    foreach ($cases as $case) {
        if ($workspace === 'journey-' . $case) return $case;
    }
    return null;
}

function studioJourneyLoginResponse(string $html, mixed $case, mixed $locale): string {
    if (!is_string($case)) return $html;
    if ($case === 'source-aurora-21' || studioPersonalCase($case)) {
        $workspace = $case;
    } elseif (studioJourneyCase('journey-' . $case) !== null) {
        $workspace = 'journey-' . $case;
    } else {
        return $html;
    }
    $lang = $locale === 'zh-Hans' ? 'zh-Hans' : 'en';
    $target = '/OntoGraph/decisions/?lang=' . $lang . '&workspace=' . $workspace;
    $default = "window.location.assign(DGLocale.path(base + '/'));";
    if (substr_count($html, $default) !== 1) return $html;
    return str_replace($default, 'window.location.assign(' . json_encode($target, JSON_HEX_TAG | JSON_THROW_ON_ERROR) . ');', $html);
}
