const terminal = new Terminal({
    fontFamily: '"Cascadia Mono", Consolas, "DejaVu Sans Mono", monospace',
    fontSize: 14,
    lineHeight: 1.22,
    cursorBlink: true,
    cursorStyle: 'bar',
    cursorWidth: 2,
    minimumContrastRatio: 4.5,
    theme: {
        background: '#121820', foreground: '#dce4eb',
        cursor: '#78e0d0', selectionBackground: '#354e66',
        black: '#26323f', red: '#f48787', green: '#8ed4a2', yellow: '#e8c477',
        blue: '#81b5f0', magenta: '#c5a1e8', cyan: '#79d1d1', white: '#dce4eb',
        brightBlack: '#8694a4', brightRed: '#ffa5a5', brightGreen: '#b1edbd',
        brightYellow: '#ffdc93', brightBlue: '#a6cfff', brightMagenta: '#dfbcff',
        brightCyan: '#a0eded', brightWhite: '#f7fafc'
    }
});
const fit = new FitAddon.FitAddon();
terminal.loadAddon(fit);
terminal.open(document.getElementById('terminal'));
terminal.attachCustomKeyEventHandler(event => {
    if ((!event.ctrlKey && !event.metaKey) || event.altKey || event.shiftKey) return true;
    const key = event.key.toLowerCase();
    // 浏览器触发原生 paste 事件，由 xterm 将剪贴板文本发送到 SSH。
    if (key === 'v') return false;
    return !(key === 'c' && terminal.hasSelection());
});
fit.fit();
const localDocker = new URLSearchParams(location.search).get('mode') === 'docker';
const url = new URL(localDocker ? '/api/docker/terminal' : '/api/vehicle/terminal', location.href);
url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
url.search = location.search;
const socket = new WebSocket(url);
function status(text) {
    if (parent === window) document.title = text;
    else parent.postMessage({type:localDocker?'docker-terminal-status':'vehicle-ssh-status', text}, location.origin);
}
function send(event) {
    if (socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify(event));
}
socket.onopen = () => {
    send({type:'resize', cols:terminal.cols, rows:terminal.rows});
    status(localDocker?'Docker 终端已连接': '终端已就绪 · ' + url.searchParams.get('username') + '@' + url.searchParams.get('host'));
    terminal.focus();
};
let supplySpace = !localDocker && url.searchParams.get('auth') === 'profile';
const passwordPrompt = url.searchParams.get('username') + '@' + url.searchParams.get('host') + "'s password:";
socket.onmessage = event => terminal.write(event.data, () => {
    if (!supplySpace || socket.readyState !== WebSocket.OPEN) return;
    const buffer = terminal.buffer.active;
    let row = buffer.baseY + buffer.cursorY;
    let line = buffer.getLine(row);
    let prompt = line?.translateToString(true) || '';
    while (line?.isWrapped && row > 0) {
        line = buffer.getLine(--row);
        prompt = line.translateToString(false) + prompt;
    }
    if (prompt.trim() === passwordPrompt) {
        supplySpace = false;
        send({type:'input', data:' \r'});
    }
});
socket.onclose = event => {
    status(event.wasClean ? '终端会话已结束' : '终端连接已中断');
    terminal.options.disableStdin = true;
};
terminal.onData(data => send({type:'input', data}));
terminal.onResize(size => send({type:'resize', ...size}));
new ResizeObserver(entries => {
    if (entries[0].contentRect.width > 0) fit.fit();
}).observe(document.body);
window.addEventListener('pagehide', () => socket.close());
