<?php
// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
declare(strict_types=1);

function decisionCanEdit(array $user): bool {
    return in_array($user['role'] ?? '', ['admin', 'editor', 'reviewer'], true);
}

function decisionValidWriteToken(array $identity, array $server): bool {
    $expected = $identity['csrfToken'] ?? null;
    $received = $server['HTTP_X_CSRF_TOKEN'] ?? null;
    return is_string($expected) && $expected !== '' && is_string($received)
        && hash_equals($expected, $received)
        && ($server['HTTP_SEC_FETCH_SITE'] ?? '') !== 'cross-site';
}
