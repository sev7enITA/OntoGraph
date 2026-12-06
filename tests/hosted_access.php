<?php
// SPDX-FileCopyrightText: 2026 OnToGraPh contributors
// SPDX-License-Identifier: MIT
declare(strict_types=1);
require __DIR__ . '/../deploy/hosted-decisions/access.php';

foreach (['admin' => true, 'editor' => true, 'reviewer' => true, 'viewer' => false, '' => false] as $role => $allowed) {
    if (decisionCanEdit(['role' => $role]) !== $allowed) throw new RuntimeException('Unexpected role decision.');
}
$identity = ['csrfToken' => 'synthetic-request-token'];
$headers = ['HTTP_X_CSRF_TOKEN' => $identity['csrfToken']];
if (!decisionValidWriteToken($identity, $headers)
    || decisionValidWriteToken($identity, [])
    || decisionValidWriteToken([], [])
    || decisionValidWriteToken($identity, ['HTTP_X_CSRF_TOKEN' => 'stale'])
    || decisionValidWriteToken($identity, $headers + ['HTTP_SEC_FETCH_SITE' => 'cross-site'])) {
    throw new RuntimeException('Unexpected write-token decision.');
}
echo "Hosted role and write-token checks passed.\n";
