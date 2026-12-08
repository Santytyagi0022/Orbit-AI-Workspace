const $ = (id) => document.getElementById(id);

let active = null;
let busy = false;
let providers = [];
let selected = 'gemini';

async function api(path, method = 'GET', data) {
    const r = await fetch('/api/' + path, {
        method,
        headers: {
            'Content-Type': 'application/json',
            'X-Local-Token': document.querySelector('meta[name=local-token]').content
        },
        body: data === undefined ? undefined : JSON.stringify(data)
    });

    const out = await r.json();
    if (!r.ok) {
        throw Error(out.error || 'Request failed');
    }
    return out;
}

function error(e) {
    $('error').textContent = e.message || String(e);
    $('error').hidden = false;
}

function clearError() {
    $('error').hidden = true;
}

function lock(v) {
    busy = v;
    for (const id of ['send', 'model', 'new']) {
        $(id).disabled = v;
    }
    document.querySelectorAll('#history button').forEach((b) => {
        b.disabled = v;
    });
    $('hint').textContent = v
        ? 'Waiting for the selected model…'
        : 'Enter to send · Shift + Enter for a new line';
}

function node(tag, cls, text) {
    const e = document.createElement(tag);
    if (cls) {
        e.className = cls;
    }
    if (text !== undefined) {
        e.textContent = text;
    }
    return e;
}

function renderMessage(m) {
    const row = node('div', 'message ' + m.role);
    const bubble = node('div', 'bubble');

    if (m.role === 'assistant') {
        row.append(node('div', 'avatar', '✳'));
        bubble.append(
            node(
                'div',
                'meta',
                providers.find((p) => p.id === m.model)?.name || 'Assistant'
            )
        );
    }

    bubble.append(node('div', 'content', m.content));

    if (m.role === 'assistant') {
        const copy = node('button', 'copy', 'Copy response');
        copy.onclick = async () => {
            try {
                await navigator.clipboard.writeText(m.content);
                copy.textContent = 'Copied';
            } catch (e) {
                error(e);
            }
        };
        bubble.append(copy);
    }

    row.append(bubble);
    $('messages').append(row);
}

function scroll() {
    $('feed').scrollTop = $('feed').scrollHeight;
}

async function refresh() {
    const chats = await api('chats');
    $('history').replaceChildren();

    for (const c of chats) {
        const row = node('div', 'chat-row' + (c.id === active ? ' active' : ''));
        const name = node('button', 'chat-name', c.title);
        name.title = c.title;
        name.onclick = () => openChat(c.id).catch(error);

        const rename = node('button', 'mini', '✎');
        rename.title = 'Rename chat';
        rename.onclick = async () => {
            const t = window.prompt('Rename conversation', c.title);
            if (t?.trim()) {
                try {
                    await api('chats/' + c.id, 'PATCH', { title: t });
                    if (active === c.id) {
                        $('title').textContent = t;
                    }
                    await refresh();
                } catch (e) {
                    error(e);
                }
            }
        };

        const del = node('button', 'mini', '×');
        del.title = 'Delete chat';
        del.onclick = async () => {
            if (!confirm('Delete this conversation permanently?')) {
                return;
            }
            try {
                await api('chats/' + c.id, 'DELETE');
                if (active === c.id) {
                    newChat();
                }
                await refresh();
            } catch (e) {
                error(e);
            }
        };

        row.append(name, rename, del);
        $('history').append(row);
    }

    if (busy) {
        document.querySelectorAll('#history button').forEach((b) => {
            b.disabled = true;
        });
    }
}

async function openChat(id) {
    if (busy) {
        return;
    }
    clearError();
    const data = await api('chats/' + id);
    active = id;
    selected = data.chat.model;
    $('model').value = selected;
    $('title').textContent = data.chat.title;
    $('messages').replaceChildren();
    data.messages.forEach(renderMessage);
    $('welcome').hidden = data.messages.length > 0;
    await refresh();
    document.querySelector('.shell').classList.remove('mobile-open');
    scroll();
}

function newChat() {
    if (busy) {
        return;
    }
    active = null;
    $('title').textContent = 'New chat';
    $('messages').replaceChildren();
    $('welcome').hidden = false;
    $('prompt').value = '';
    resize();
    clearError();
    document.querySelectorAll('.chat-row').forEach((r) => {
        r.classList.remove('active');
    });
    $('prompt').focus();
}

$('new').onclick = newChat;

$('toggle').onclick = () => {
    const shell = document.querySelector('.shell');
    shell.classList.toggle(innerWidth <= 700 ? 'mobile-open' : 'collapsed');
};

$('model').onchange = async () => {
    selected = $('model').value;
    clearError();
    if (active !== null) {
        try {
            await api('chats/' + active, 'PATCH', { model: selected });
        } catch (e) {
            error(e);
        }
    }
};

function resize() {
    $('prompt').style.height = 'auto';
    $('prompt').style.height =
        Math.min($('prompt').scrollHeight, 180) + 'px';
}

$('prompt').oninput = resize;
$('prompt').onkeydown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
        e.preventDefault();
        $('composer').requestSubmit();
    }
};

document.querySelectorAll('[data-prompt]').forEach((b) => {
    b.onclick = () => {
        $('prompt').value = b.dataset.prompt;
        resize();
        $('prompt').focus();
    };
});

$('composer').onsubmit = async (e) => {
    e.preventDefault();
    if (busy) {
        return;
    }

    const message = $('prompt').value.trim();
    if (!message) {
        return;
    }

    clearError();
    lock(true);
    let pending;

    try {
        if (active === null) {
            active = (await api('chats', 'POST', { model: selected })).id;
            await refresh();
        }

        $('welcome').hidden = true;
        pending = node('div', 'message user');
        const bubble = node('div', 'bubble');
        bubble.append(node('div', 'content', message));
        pending.append(bubble);
        $('messages').append(pending);
        $('prompt').value = '';
        resize();
        scroll();

        await api('chats/' + active + '/send', 'POST', {
            message,
            model: selected
        });

        const id = active;
        lock(false);
        await openChat(id);
    } catch (e) {
        pending?.remove();
        $('prompt').value = message;
        resize();
        error(e);
        if (!$('messages').children.length) {
            $('welcome').hidden = false;
        }
    } finally {
        lock(false);
        $('prompt').focus();
    }
};

(async () => {
    try {
        providers = await api('models');
        for (const p of providers) {
            const opt = node(
                'option',
                '',
                p.name +
                    ' · ' +
                    p.model +
                    (p.configured ? '' : ' (key missing)')
            );
            opt.value = p.id;
            $('model').append(opt);
        }

        selected =
            providers.find((p) => p.configured)?.id || 'gemini';
        $('model').value = selected;
        await refresh();
    } catch (e) {
        error(e);
    }
})();
