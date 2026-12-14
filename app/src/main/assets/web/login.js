function translateLoginError(msg) {
    if (!msg) return '登录失败';
    if (msg === 'Wrong access code.') return '访问码错误';
    if (msg.indexOf('Too many attempts.') === 0) {
        var m = msg.match(/Try again in (\d+) seconds/);
        return m ? ('尝试次数过多，请 ' + m[1] + ' 秒后重试') : '尝试次数过多，请稍后重试';
    }
    if (msg.indexOf('Access code required.') === 0) return '请输入访问码';
    return msg;
}

document.getElementById('login-form').addEventListener('submit', function (event) {
    event.preventDefault();

    const code = document.getElementById('code').value;
    const errorDiv = document.getElementById('login-error');
    errorDiv.style.display = 'none';

    fetch('/api/login', {
        method: 'POST',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: 'code=' + encodeURIComponent(code)
    })
    .then(function (response) {
        return response.json().then(function (data) {
            return {ok: response.ok, data: data};
        });
    })
    .then(function (result) {
        if (result.ok && result.data.success) {
            window.location.reload();
            return;
        }
        errorDiv.textContent = translateLoginError(result.data.error);
        errorDiv.style.display = 'block';
    })
    .catch(function (e) {
        errorDiv.textContent = '请求失败: ' + e.message;
        errorDiv.style.display = 'block';
    });
});
