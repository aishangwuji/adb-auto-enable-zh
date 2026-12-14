let autoRefreshPaused = false;
let logsRefreshInterval;

function showActivity(text) {
    const bar = document.getElementById('top-status-bar');
    const spinner = document.getElementById('status-spinner');
    const textEl = document.getElementById('status-text');
    bar.className = 'status-bar';
    spinner.style.display = 'block';
    textEl.textContent = text;
}

function showResult(text, isSuccess) {
    const bar = document.getElementById('top-status-bar');
    const spinner = document.getElementById('status-spinner');
    const textEl = document.getElementById('status-text');
    bar.className = 'status-bar ' + (isSuccess ? 'success' : 'error');
    spinner.style.display = 'none';
    textEl.textContent = text;
}

function translateReason(reason) {
    if (!reason) return '';
    const map = {
        'Secure Settings permission unavailable and wireless debugging is off': '缺少安全设置权限且无线调试未开启',
        'port not found': '未找到无线调试端口',
        'could not switch port': '无法切换目标端口',
        'target port not reachable': '目标端口不可达',
        'permission denied': '权限被拒绝',
        'no valid IP address': '无有效 IP 地址',
        'Android turned wireless debugging off': '系统已关闭无线调试',
        'interrupted': '执行被中断'
    };
    return map[reason] || reason;
}

function translateBootStatus(status) {
    if (!status || status === 'Not run yet') return '尚未运行';
    const progress = {
        'Boot configuration starting...': '正在启动开机配置...',
        'Discovering ADB port...': '正在探测无线调试端口...',
        'mDNS failed, scanning ports...': 'mDNS 未发现端口，正在扫描...',
        'Verifying wireless debugging...': '正在校验无线调试状态...'
    };
    if (progress[status]) return progress[status];
    if (status === 'Success - wireless debugging enabled (port switch off)') {
        return '成功 - 无线调试已开启（已关闭端口切换）';
    }
    let m = status.match(/^Switching to port (\d+)\.\.\.$/);
    if (m) return '正在切换至端口 ' + m[1] + '...';
    m = status.match(/^Success - ADB on port (\d+)$/);
    if (m) return '成功 - ADB 已切换至端口 ' + m[1];
    m = status.match(/^Success - ADB at (.+):(\d+)$/);
    if (m) return '成功 - ADB 已运行在 ' + m[1] + ':' + m[2];

    m = status.match(/^Success - port (\d+) is available(?: \(attempt reported: (.+)\))?$/);
    if (m) {
        return '成功 - 端口 ' + m[1] + ' 已可用' +
            (m[2] ? '（上次记录: ' + translateReason(m[2]) + '）' : '');
    }

    m = status.match(/^Failed after (\d+) attempts(?: \(last: (.+)\))?$/);
    if (m) {
        return '失败（已重试 ' + m[1] + ' 次' +
            (m[2] ? '，原因: ' + translateReason(m[2]) : '') + '）';
    }

    if (status.indexOf('Failed - ') === 0) {
        return '失败 - ' + translateReason(status.slice('Failed - '.length));
    }
    return status;
}

function translateApiMessage(msg) {
    if (!msg) return '';
    const exact = {
        'Web server enabled': 'Web 服务已开启',
        'Web server disabled (will stop shortly)': 'Web 服务已关闭（即将停止）',
        'Port switching enabled': '端口切换已开启',
        'Port switching disabled': '端口切换已关闭',
        'Pairing successful! Attempting to self-grant permissions...': '配对成功，正在后台尝试自动授权...',
        'Pairing failed. Make sure wireless debugging is enabled and code is correct.': '配对失败，请确认已开启无线调试且配对码正确',
        'Port and code required': '请输入端口和配对码',
        'Pairing code must be 6 digits': '配对码必须为 6 位数字',
        'Invalid port range (1-65535)': '端口范围无效（1-65535）',
        'Invalid port number': '端口号格式无效',
        'Port required': '请输入端口号',
        'Wait a few seconds before trying to pair again.': '操作过于频繁，请等待几秒后重试',
        'Secure Settings permission granted.': '安全设置权限已授予',
        'The device refused the permission. Its developer-security policy may block it.': '设备拒绝授权，系统安全策略可能拦截了该请求',
        'Pair the device before requesting the Secure Settings permission.': '请先完成设备配对后再申请权限',
        'Could not find the wireless debugging port. Turn wireless debugging on and try again.': '未找到无线调试端口，请开启无线调试后重试',
        'A permission request is already running. Try again when it finishes.': '权限申请正在进行中，请稍候再试',
        'Port switching is turned off.': '端口切换已关闭',
        'Port switching is turned off in settings.': '当前设置已关闭端口切换',
        'Another port configuration is already running.': '已有端口配置任务正在运行',
        'A port configuration is already running. Try again when it finishes.': '已有端口配置任务正在运行，请完成后再试',
        'Boot configuration test started': '开机配置测试已启动',
        'Boot test started. Check logs below for progress.': '开机配置测试已启动，请查看下方日志',
        'Port switch started. Check logs below for status.': '已发起端口切换，请查看下方日志',
        'Pairing reset successfully': '配对凭据已重置',
        'Pairing reset successful. Please pair again.': '配对凭据已重置，请重新配对',
        'enabled must be true or false': 'enabled 参数必须为 true 或 false',
        'Unrecognized Host header. Use the device\'s IP address or localhost.': '请求 Host 头未获允许，请使用设备 IP 或 localhost 访问',
        'Request body too large.': '请求体过大',
        'Cross-origin request refused.': '已拒绝跨域请求',
        'Internal error. Check the logs on the device.': '服务端内部错误，请查看设备端日志',
        'Wrong access code.': '访问码错误',
        'Opened battery optimization dialog': '已在手机端打开电池优化授权弹窗',
        'Opened vendor keep-alive page': '已在手机端打开厂商后台保活设置页',
        'Opened app details page': '已在手机端打开应用详情设置页',
        'Unable to open settings page from background': '无法从后台拉起设置页，请在手机端应用内点击',
        'action must be battery or vendor': 'action 参数必须为 battery 或 vendor'
    };
    if (exact[msg]) return exact[msg];

    let m = msg.match(/^Target port updated successfully to (\d+)$/);
    if (m) return '目标端口已更新为 ' + m[1];
    m = msg.match(/^Switching to port (\d+) initiated$/);
    if (m) return '已发起切换至端口 ' + m[1];
    m = msg.match(/^Too many attempts\. Try again in (\d+) seconds\.$/);
    if (m) return '尝试次数过多，请 ' + m[1] + ' 秒后重试';
    return msg;
}

function lastKnownPortText(data) {
    if (data.currentPort > 0) {
        return String(data.currentPort);
    }
    if (data.portState === 'discovering') {
        return '正在探测...';
    }
    if (data.portState === 'failed') {
        return '未找到';
    }
    if (data.lastKnownPort > 0) {
        return data.lastKnownPort + '（无响应）';
    }
    return '尚未探测';
}

function lastStatusText(data) {
    const rawStatus = data.lastStatus || '';
    const translated = translateBootStatus(rawStatus);
    const portSwitching = data.switchPortEnabled !== false;
    if (portSwitching && data.adb5555Available && /^Failed/.test(rawStatus)) {
        return translated + '（但端口 ' + data.targetPort + ' 当前可用）';
    }
    return translated;
}

function refreshStatus() {
    fetch('/api/status')
        .then(r => r.json())
        .then(data => {
            const switchPortEnabled = data.switchPortEnabled !== false;

            document.getElementById('pairing-status').innerHTML = data.isPaired ?
                '<span class="status good">✓ 已配对</span>' :
                '<span class="status bad">✗ 未配对</span>';
            if (!switchPortEnabled) {
                document.getElementById('port-status').innerHTML =
                    '<span class="status">未启用（端口切换已关闭）</span>';
            } else {
                document.getElementById('port-status').innerHTML = data.adb5555Available ?
                    '<span class="status good">✓ 可连接</span>' :
                    '<span class="status bad">✗ 不可达</span>';
            }
            document.getElementById('last-status').textContent = lastStatusText(data);
            document.getElementById('current-port').textContent = lastKnownPortText(data);

            const portInput = document.getElementById('target-port-input');
            if (document.activeElement !== portInput) {
                portInput.value = data.targetPort;
            }

            if (data.isPaired) {
                document.getElementById('pairing-card').style.display = 'none';
                document.getElementById('paired-card').style.display = 'block';
            } else {
                document.getElementById('pairing-card').style.display = 'block';
                document.getElementById('paired-card').style.display = 'none';
            }

            if (data.isPaired && data.secureSettingsGranted === false) {
                document.getElementById('secure-settings-card').style.display = 'block';
                document.getElementById('wireless-debugging-status').innerHTML = data.wirelessDebuggingOn ?
                    '<span class="status good">已开启</span>' :
                    '<span class="status bad">未开启</span>';
            } else {
                document.getElementById('secure-settings-card').style.display = 'none';
            }

            if (data.adb5555Available || !switchPortEnabled) {
                document.getElementById('switch-card').style.display = 'none';
            } else {
                document.getElementById('switch-card').style.display = 'block';
            }

            document.getElementById('switch-port-status').innerHTML = switchPortEnabled ?
                '<span class="status good">已开启</span>' :
                '<span class="status">已关闭</span>';
            document.getElementById('switch-port-off-btn').style.display = switchPortEnabled ? 'inline-block' : 'none';
            document.getElementById('switch-port-on-btn').style.display = switchPortEnabled ? 'none' : 'inline-block';

            if (typeof data.batteryExempt === 'boolean') {
                document.getElementById('battery-exempt-status').innerHTML = data.batteryExempt ?
                    '<span class="status good">✓ 已忽略</span>' :
                    '<span class="status bad">✗ 未忽略</span>';
            }
            if (data.vendorName) {
                document.getElementById('vendor-name').textContent = data.vendorName;
            }
            if (data.keepAliveGuide) {
                document.getElementById('keepalive-guide').textContent = data.keepAliveGuide;
            }
            if (data.keepAliveButton) {
                document.getElementById('vendor-keepalive-btn').textContent = data.keepAliveButton;
            }

            const saveSwitchBtn = document.getElementById('save-switch-button');
            saveSwitchBtn.disabled = !switchPortEnabled;
            saveSwitchBtn.style.opacity = switchPortEnabled ? '' : '0.5';
            saveSwitchBtn.style.cursor = switchPortEnabled ? '' : 'not-allowed';
            document.getElementById('port-switch-off-note').style.display = switchPortEnabled ? 'none' : 'block';
        });
}

function openKeepAlive(action) {
    showActivity('正在手机端打开保活设置...');

    fetch('/api/keepalive', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'action=' + encodeURIComponent(action)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showResult(translateApiMessage(data.message), true);
            setTimeout(refreshStatus, 2000);
        } else {
            showResult(translateApiMessage(data.message || data.error) || '打开设置失败', false);
        }
    })
    .catch(e => {
        showResult('请求失败: ' + e.message, false);
    });
}

function saveTargetPort() {
    const port = document.getElementById('target-port-input').value;

    showActivity('正在保存目标端口...');

    fetch('/api/port', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'port=' + encodeURIComponent(port)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showResult(translateApiMessage(data.message), true);
            refreshStatus();
        } else {
            showResult(translateApiMessage(data.error) || '更新端口失败', false);
        }
    })
    .catch(e => {
        showResult('请求失败: ' + e.message, false);
    });
}

function saveAndSwitchPort() {
    const port = document.getElementById('target-port-input').value;

    showActivity('正在保存并切换端口...');

    fetch('/api/port', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'port=' + encodeURIComponent(port)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            return fetch('/api/switch', {method: 'POST'});
        } else {
            throw new Error(translateApiMessage(data.error) || '更新端口失败');
        }
    })
    .then(r => r.json())
    .then(data => {
        if (data.success === false) {
            showResult('端口已保存。' + translateApiMessage(data.message), true);
            refreshStatus();
            return;
        }
        showResult('端口已保存，已发起切换，请查看下方日志。', true);
        refreshStatus();
        refreshLogs();
    })
    .catch(e => {
        showResult('请求失败: ' + e.message, false);
    });
}

function toggleSwitchPort(enable) {
    showActivity('正在更新端口切换设置...');

    fetch('/api/switchport', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'enabled=' + enable
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            const detail = data.switchPortEnabled ?
                '下次开机将自动切换至目标端口' :
                '下次开机将仅开启无线调试';
            showResult(translateApiMessage(data.message) + '（' + detail + '）', true);
            refreshStatus();
        } else {
            showResult(translateApiMessage(data.error) || '更新设置失败', false);
        }
    })
    .catch(e => {
        showResult('请求失败: ' + e.message, false);
    });
}

function toggleWebServer(enable) {
    if (!enable && !confirm('确定要关闭 Web 服务吗？关闭后需在手机端重新打开应用才能恢复访问。')) {
        return;
    }

    showActivity('正在更新 Web 服务设置...');

    fetch('/api/webserver', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'enabled=' + enable
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showResult(translateApiMessage(data.message), true);
        } else {
            showResult(translateApiMessage(data.error) || '更新设置失败', false);
        }
    })
    .catch(() => {
        showResult('Web 服务设置已更新；若已关闭，连接将在稍后断开。', true);
    });
}

function refreshLogs() {
    fetch('/api/logs')
        .then(r => r.json())
        .then(data => {
            const container = document.getElementById('logs-container');
            const wasScrolledToBottom = container.scrollHeight - container.clientHeight <= container.scrollTop + 1;
            const rawLogs = data.logs || '';
            container.textContent = (rawLogs === 'No logs found for ADBAutoEnable' || !rawLogs)
                ? '暂无日志'
                : rawLogs;
            if (wasScrolledToBottom) {
                container.scrollTop = container.scrollHeight;
            }
        })
        .catch(e => {
            document.getElementById('logs-container').textContent = '加载日志失败: ' + e.message;
        });
}

function copyLogs() {
    const logs = document.getElementById('logs-container').textContent;
    const btn = document.getElementById('copy-logs-btn');

    if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(logs).then(() => {
            const originalText = btn.textContent;
            btn.textContent = '✓ 已复制';
            setTimeout(() => { btn.textContent = originalText; }, 2000);
        }).catch(() => {
            copyLogsViaTextarea(logs, btn);
        });
    } else {
        copyLogsViaTextarea(logs, btn);
    }
}

function copyLogsViaTextarea(text, btn) {
    const textarea = document.createElement('textarea');
    textarea.value = text;
    document.body.appendChild(textarea);
    textarea.select();
    document.execCommand('copy');
    document.body.removeChild(textarea);

    const originalText = btn.textContent;
    btn.textContent = '✓ 已复制';
    setTimeout(() => { btn.textContent = originalText; }, 2000);
}

function resetPairing() {
    if (confirm('确定要重置配对吗？重置后需要重新配对。')) {
        showActivity('正在重置配对凭据...');
        fetch('/api/reset', {
            method: 'POST'
        })
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                showResult(translateApiMessage(data.message), true);
                setTimeout(refreshStatus, 3000);
            } else {
                showResult('重置失败: ' + (translateApiMessage(data.error) || '未知错误'), false);
            }
        })
        .catch(e => {
            showResult('请求失败: ' + e.message, false);
        });
    }
}

function pairDevice() {
    const port = document.getElementById('pair-port').value;
    const code = document.getElementById('pair-code').value;

    showActivity('正在配对设备并尝试自动授权...');

    fetch('/api/pair', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'port=' + encodeURIComponent(port) + '&code=' + encodeURIComponent(code)
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showResult(translateApiMessage(data.message), true);
            setTimeout(refreshStatus, 2000);
        } else {
            showResult(translateApiMessage(data.error) || '配对失败', false);
        }
    })
    .catch(e => {
        showResult('请求失败: ' + e.message, false);
    });
}

function retrySecureSettingsPermission() {
    const button = document.getElementById('secure-settings-retry-button');

    button.disabled = true;
    showActivity('正在重新申请安全设置权限...');

    fetch('/api/permission', {method: 'POST'})
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                showResult(translateApiMessage(data.message), true);
            } else {
                showResult(translateApiMessage(data.message || data.error) || '权限申请失败', false);
            }
            refreshStatus();
            refreshLogs();
        })
        .catch(e => {
            showResult('请求未完成（' + e.message + '），请稍后刷新状态。', false);
        })
        .finally(() => {
            button.disabled = false;
        });
}

function switchPort() {
    showActivity('正在切换 ADB 目标端口...');

    fetch('/api/switch', {method: 'POST'})
        .then(r => r.json())
        .then(data => {
            if (data.success === false) {
                showResult(translateApiMessage(data.message), false);
            } else {
                showResult(translateApiMessage(data.message) || '已发起端口切换', true);
            }
            setTimeout(() => {
                refreshStatus();
                refreshLogs();
            }, 5000);
        })
        .catch(e => {
            showResult('切换失败: ' + e.message, false);
        });
}

function runTest() {
    showActivity('正在运行开机配置测试...');

    fetch('/api/test', {method: 'POST'})
        .then(r => r.json())
        .then(data => {
            showResult(translateApiMessage(data.message) || '测试流程已启动', true);
            setTimeout(refreshLogs, 3000);
        })
        .catch(e => {
            showResult('测试失败: ' + e.message, false);
        });
}

document.addEventListener('DOMContentLoaded', function() {
    const logsContainer = document.getElementById('logs-container');
    const pausedIndicator = document.getElementById('paused-indicator');

    logsContainer.addEventListener('mousedown', function() {
        autoRefreshPaused = true;
        pausedIndicator.style.display = 'inline';
        clearInterval(logsRefreshInterval);
    });

    document.addEventListener('mouseup', function() {
        setTimeout(() => {
            if (window.getSelection().toString().length === 0) {
                autoRefreshPaused = false;
                pausedIndicator.style.display = 'none';
                startLogsAutoRefresh();
            }
        }, 100);
    });
});

function startLogsAutoRefresh() {
    if (!autoRefreshPaused) {
        logsRefreshInterval = setInterval(() => {
            if (!autoRefreshPaused) {
                refreshLogs();
            }
        }, 3000);
    }
}

refreshStatus();
refreshLogs();

setInterval(refreshStatus, 5000);
startLogsAutoRefresh();
