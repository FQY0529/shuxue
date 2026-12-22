#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
柯西刷题页生成器：把 Markdown 题库转成单文件 HTML 刷题页（学生打开即用）。

支持两种题块（可混排）：
  1) 题卡式（计算/证明题）——兼容竞赛卷格式：
     > [!question] 一、（本题 15 分）
     > 题干（含 $LaTeX$）
     **证明**：
     解答内容……（到下一题或文件尾）
  2) 选择题——标准模板：
     ### 1. 单选题
     题干
     - A. 选项
     - B. 选项
     - C. 选项
     - D. 选项
     **答案**：B

用法：python3 md2quiz.py 题库.md [-o 输出.html]
"""
import re, sys, json, html, pathlib, argparse

# ---------- Markdown 解析 ----------

def strip_frontmatter(text):
    if text.startswith('---'):
        end = text.find('\n---', 3)
        if end != -1:
            text = text[end + 4:]
    return text

def parse_markdown(md_text):
    """返回 {title, questions:[{id,type,label,stem,options,answer,solution}]}"""
    lines = strip_frontmatter(md_text).splitlines()
    title = ''
    questions = []
    i = 0
    n = len(lines)

    # 题库标题：第一个一级标题
    for ln in lines:
        s = ln.strip()
        if s.startswith('# ') and not title:
            title = s[2:].strip()
            break

    # 题卡式：> [!question] 开头
    q_re = re.compile(r'^>\s*\[!question\]\s*(.*)$')
    # 答案标记：**证明**： / **解**： / **解答**： / **解：** 等
    ans_re = re.compile(r'^\*\*(?:证明|解|解答|详解|答案|分析)\*\*\s*[:：]\s*')
    # 选择题选项
    opt_re = re.compile(r'^[-*]\s*([A-H])[\.、．)]\s*(.+)$')

    def flush_card(q):
        if q and q.get('stem'):
            questions.append(q)

    cur = None          # 当前题卡式题目
    cur_ans = []        # 当前答案行
    in_answer = False
    pending_choice = None  # 选择题累积
    pending_topic = ''     # 待分配的知识点

    def flush_choice():
        nonlocal pending_choice
        if pending_choice and pending_choice.get('stem') and pending_choice.get('answer'):
            questions.append(pending_choice)
        pending_choice = None

    for raw in lines:
        line = raw.rstrip()
        s = line.strip()

        # 题卡式 callout 开始
        m = q_re.match(s)
        if m:
            flush_choice()
            if cur:
                cur['solution'] = '\n'.join(cur_ans).strip()
                flush_card(cur)
            cur = {'type': 'card', 'label': m.group(1).strip(), 'stem': [], 'solution': [], 'topic': pending_topic}
            pending_topic = ''
            in_answer = False
            cur_ans = []
            continue

        # 答案标记
        if cur is not None and ans_re.match(s):
            in_answer = True
            cur_ans.append(re.sub(r'^\*\*(?:证明|解|解答|详解|答案|分析)\*\*\s*[:：]\s*', '', s))
            continue

        # 一级/二级标题：结束当前答案/题卡（文件内新章节）
        if s.startswith('# ') or s.startswith('## '):
            if cur:
                cur['solution'] = '\n'.join(cur_ans).strip()
                flush_card(cur)
                cur = None
            in_answer = False
            cur_ans = []
            flush_choice()
            continue

        # 处理 ### 之前的 > 知识点：行
        mt = re.match(r'^>\s*知识点[:：]\s*(.+)$', s)
        if mt and cur is None and pending_choice is None:
            pending_topic = mt.group(1).strip()
            continue

        if cur is not None:
            mt = re.match(r'^>\s*知识点[:：]\s*(.+)$', s)
            if mt:
                cur['topic'] = mt.group(1).strip()
                continue
            if in_answer:
                cur_ans.append(line)
            else:
                # 题干：去掉 callout 引用符 "> "
                body = re.sub(r'^>\s?', '', line)
                cur['stem'].append(body)
            continue

        # 选择题解析
        if s.startswith('### ') or s.startswith('## '):
            flush_choice()
            pending_choice = {'type': 'choice', 'label': s.lstrip('#').strip(),
                              'stem': [], 'options': [], 'answer': '', 'topic': pending_topic}
            pending_topic = ''
            continue
        if pending_choice is not None:
            mt = re.match(r'^>\s*知识点[:：]\s*(.+)$', s)
            if mt:
                pending_choice['topic'] = mt.group(1).strip()
                pending_topic = ''
                continue
            mo = opt_re.match(s)
            if mo:
                pending_choice['options'].append({'key': mo.group(1), 'text': mo.group(2).strip()})
                continue
            ma = re.match(r'^\*\*答案\*\*\s*[:：]\s*(.+)$', s)
            if ma:
                pending_choice['answer'] = ma.group(1).strip()
                # 答案后的解析（可选）
                pending_choice['solution'] = ''
                continue
            if s.startswith('**解析') or s.startswith('**说明'):
                pending_choice['solution'] = s
                continue
            if s == '---' or s.startswith('#'):
                flush_choice()
                pending_choice = None
                continue
            if s:
                pending_choice['stem'].append(s)

    if cur:
        cur['solution'] = '\n'.join(cur_ans).strip()
        flush_card(cur)
    flush_choice()

    # 整理
    out = []
    for idx, q in enumerate(questions, 1):
        stem = '\n'.join(q['stem']).strip()
        if q['type'] == 'card':
            out.append({'id': 'q%d' % idx, 'type': 'card', 'label': q['label'],
                        'stem': stem, 'solution': (q['solution'] or '').strip(),
                        'topic': q.get('topic', '')})
        else:
            ans = (q.get('answer') or '').strip()
            # 判断题：无选项且答案为对/错
            if not q.get('options') and re.match(r'^(正确|错误|对|错|true|false|T|F|√|×)$', ans, re.I):
                qtype = 'judge'
                answer = 'true' if re.match(r'^(正确|对|true|T|√)$', ans, re.I) else 'false'
            elif not q.get('options') and ans:
                # 无选项且答案为文字 → 填空题/计算题，归为 card（显示答案模式）
                out.append({'id': 'q%d' % idx, 'type': 'card', 'label': q['label'],
                            'stem': '\n'.join(q['stem']).strip(), 'solution': ans,
                            'topic': q.get('topic', '')})
                continue
            else:
                qtype = 'choice'
                answer = re.sub(r'[^A-H]', '', ans.upper())
            out.append({'id': 'q%d' % idx, 'type': qtype, 'label': q['label'],
                        'stem': '\n'.join(q['stem']).strip(),
                        'options': q.get('options') or [], 'answer': answer,
                        'solution': (q.get('solution') or '').strip(),
                        'topic': q.get('topic', '')})
    return {'title': title or '题库', 'questions': out}

# ---------- HTML 生成 ----------

def _load_katex():
    """读取本地 KaTeX 文件，返回 (css, js) 内嵌内容；找不到则返回 None 用 CDN"""
    import os
    base = os.path.dirname(os.path.abspath(__file__))
    css_p = os.path.join(base, '.temp', 'katex_embedded.css')
    js_p  = os.path.join(base, '.temp', 'katex.min.js')
    ar_p  = os.path.join(base, '.temp', 'auto-render.min.js')
    if os.path.exists(css_p) and os.path.exists(js_p) and os.path.exists(ar_p):
        css = pathlib.Path(css_p).read_text(encoding='utf-8')
        js  = pathlib.Path(js_p).read_text(encoding='utf-8')
        ar  = pathlib.Path(ar_p).read_text(encoding='utf-8')
        return css, js, ar
    return None, None, None

PAGE_TMPL = r'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__TITLE__</title>
<style>
__KATEX_CSS__
*{margin:0;padding:0;box-sizing:border-box}
:root{
  --primary:#5b6ef5;--primary-dark:#4753d6;--primary-light:#eef0ff;
  --success:#34c759;--success-light:#e8f9ee;--danger:#ff5b5b;--danger-light:#fff0f0;
  --bg:#f5f6fa;--card:#fff;--text:#1d1d2b;--muted:#8e8e9e;--border:#ececf3;
  --radius:24px;--shadow:0 8px 32px rgba(0,0,0,.08);--shadow-lg:0 16px 48px rgba(0,0,0,.12)
}
body{font-family:-apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;background:var(--bg);color:var(--text);font-size:15px;line-height:1.7;min-height:100vh}

.app{max-width:600px;margin:0 auto;padding:16px 16px 48px}

/* ===== 顶部 ===== */
.header{background:linear-gradient(135deg,var(--primary),var(--primary-dark));border-radius:var(--radius);padding:20px 20px 16px;margin-bottom:14px;box-shadow:var(--shadow);position:relative;overflow:hidden}

.header h1{color:#fff;font-size:17px;text-align:center;margin-bottom:12px;font-weight:700;position:relative;z-index:1}
.modes{display:flex;gap:6px;justify-content:center;margin-bottom:12px;position:relative;z-index:1}
.mode{padding:6px 16px;border-radius:999px;border:1.5px solid rgba(255,255,255,.3);background:rgba(255,255,255,.1);color:#fff;font-size:12px;cursor:pointer;transition:all .2s;backdrop-filter:blur(4px)}
.mode.on{background:#fff;color:var(--primary);border-color:#fff;font-weight:600;box-shadow:0 2px 8px rgba(0,0,0,.1)}
.progress-wrap{height:6px;background:rgba(255,255,255,.15);border-radius:3px;overflow:hidden;position:relative;z-index:1}
.progress-fill{height:100%;width:0;background:linear-gradient(90deg,#fff,#d4dcff);border-radius:3px;transition:width .5s cubic-bezier(.4,0,.2,1)}
.progress-text{color:rgba(255,255,255,.7);font-size:11px;text-align:right;margin-top:4px;position:relative;z-index:1}

/* ===== 知识点栏 ===== */
.topicbar{background:var(--card);border-radius:16px;padding:10px 14px;margin-bottom:14px;overflow-x:auto;white-space:nowrap;-webkit-overflow-scrolling:touch;box-shadow:0 2px 12px rgba(0,0,0,.04)}
.topicbar::-webkit-scrollbar{display:none}
.topic{flex-shrink:0;padding:6px 14px;border-radius:999px;border:1.5px solid var(--border);background:var(--bg);color:var(--muted);font-size:12px;cursor:pointer;margin-right:8px;transition:all .2s;font-weight:500}
.topic.on{background:var(--primary);color:#fff;border-color:var(--primary);font-weight:600;box-shadow:0 2px 8px rgba(91,110,245,.3)}
.topic:active{transform:scale(.93)}

/* ===== 题卡 ===== */
.qcard{background:var(--card);border-radius:var(--radius);padding:28px 24px 24px;box-shadow:var(--shadow-lg);animation:cardIn .4s cubic-bezier(.4,0,.2,1)}
@keyframes cardIn{from{opacity:0;transform:translateY(20px) scale(.98)}to{opacity:1;transform:translateY(0) scale(1)}}
.qhead{display:flex;justify-content:space-between;align-items:center;margin-bottom:16px}
.tag{font-size:11px;padding:4px 12px;border-radius:8px;font-weight:600;letter-spacing:.3px}
.tag.choice{background:var(--primary-light);color:var(--primary)}
.tag.judge{background:#fff4e6;color:#e8852a}
.tag.card,.tag.fill,.tag.calc,.tag.comp{background:var(--success-light);color:var(--success)}
.stem{font-size:16px;line-height:1.8}
.stem p{margin:0 0 12px}
.stem p:last-child{margin-bottom:0}

/* ===== 选项 ===== */
.opts{margin-top:18px;display:flex;flex-direction:column;gap:10px}
.opt{display:flex;align-items:center;gap:14px;padding:14px 16px;border:2px solid var(--border);border-radius:16px;cursor:pointer;transition:all .25s;background:var(--bg)}
.opt:hover{border-color:var(--primary);background:var(--primary-light);transform:translateY(-1px);box-shadow:0 4px 12px rgba(91,110,245,.1)}
.opt:active{transform:scale(.98)}
.opt.right{border-color:var(--success);background:var(--success-light);box-shadow:0 4px 12px rgba(52,199,89,.12)}
.opt.right .key{background:var(--success);color:#fff;transform:scale(1.05)}
.opt.wrong{border-color:var(--danger);background:var(--danger-light);box-shadow:0 4px 12px rgba(255,91,91,.12)}
.opt.wrong .key{background:var(--danger);color:#fff;transform:scale(1.05)}
.key{flex:none;width:32px;height:32px;border-radius:50%;background:#e8e8f0;color:var(--muted);display:flex;align-items:center;justify-content:center;font-size:14px;font-weight:700;transition:all .25s}
.otext{flex:1;font-size:14px;line-height:1.6}
.otext .katex{display:inline-block}

/* ===== 答案区 ===== */
.answer{margin-top:18px;border-top:2px solid var(--border);padding-top:18px;animation:fadeIn .35s ease}
@keyframes fadeIn{from{opacity:0;transform:translateY(10px)}to{opacity:1;transform:translateY(0)}}
.answer .ah{font-size:14px;font-weight:700;margin-bottom:12px;padding:6px 16px;border-radius:10px;display:inline-block}
.answer .ah.ok{background:var(--success-light);color:var(--success)}
.answer .ah.no{background:var(--danger-light);color:var(--danger)}
.sol{background:var(--bg);border-radius:14px;padding:18px;font-size:14px;line-height:1.9;border:1px solid var(--border)}
.sol p{margin:0 0 12px}
.sol p:last-child{margin-bottom:0}

/* ===== 自评 ===== */
.self{display:flex;gap:12px;margin-top:18px}
.self button{flex:1;padding:12px 0;border-radius:14px;border:none;font-size:14px;cursor:pointer;font-weight:600;transition:all .2s}
.self .ok{background:var(--success);color:#fff;box-shadow:0 4px 14px rgba(52,199,89,.25)}
.self .ok:active{transform:scale(.97)}
.self .no{background:var(--card);color:var(--muted);border:2px solid var(--border)}
.self .no.on{background:var(--danger);color:#fff;border-color:var(--danger);box-shadow:0 4px 14px rgba(255,91,91,.25)}

/* ===== 主按钮 ===== */
.flip-btn{display:block;width:100%;margin-top:18px;padding:14px 0;border-radius:14px;background:linear-gradient(135deg,var(--primary),var(--primary-dark));color:#fff;font-size:15px;border:none;cursor:pointer;font-weight:600;transition:all .25s;box-shadow:0 6px 20px rgba(91,110,245,.3)}
.flip-btn:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(91,110,245,.35)}
.flip-btn:active{transform:scale(.97)}
.next-btn{display:block;width:100%;margin-top:14px;padding:15px 0;border-radius:14px;background:linear-gradient(135deg,var(--primary),var(--primary-dark));color:#fff;font-size:15px;border:none;cursor:pointer;font-weight:600;transition:all .25s;box-shadow:0 6px 20px rgba(91,110,245,.3)}
.next-btn:hover{transform:translateY(-2px);box-shadow:0 8px 24px rgba(91,110,245,.35)}
.next-btn:active{transform:scale(.97)}
.next-btn.ghost{background:#fff;color:#666;border:2px solid var(--border);box-shadow:none;font-size:14px;padding:12px 0}
.next-btn.ghost:hover{border-color:var(--primary);color:var(--primary)}

.empty{text-align:center;color:var(--muted);padding:80px 20px;font-size:15px}

/* ===== 本地登录 ===== */
.login-mask{position:fixed;inset:0;background:linear-gradient(160deg,var(--primary),var(--primary-dark));display:flex;align-items:center;justify-content:center;padding:24px;z-index:99}
.login-card{background:#fff;border-radius:24px;padding:28px 24px 22px;width:100%;max-width:360px;box-shadow:0 16px 48px rgba(0,0,0,.25)}
.login-card h2{font-size:19px;text-align:center;margin-bottom:6px}
.login-sub{font-size:12px;color:var(--muted);text-align:center;margin-bottom:18px;line-height:1.6}
.login-card input{width:100%;padding:12px 14px;border:2px solid var(--border);border-radius:12px;font-size:15px;margin-bottom:10px;outline:none;background:var(--bg)}
.login-card input:focus{border-color:var(--primary);background:#fff}
.login-card button{width:100%;margin-top:6px;padding:13px 0;border-radius:14px;border:none;background:linear-gradient(135deg,var(--primary),var(--primary-dark));color:#fff;font-size:15px;font-weight:600;cursor:pointer}
.login-err{color:var(--danger);font-size:12px;min-height:20px;text-align:center;line-height:20px}
.linkbtn{background:none!important;color:var(--muted)!important;font-size:13px!important;font-weight:400!important;padding:8px 0!important}
.hidden{display:none!important}

/* ===== 学生 / 错题本工具条 ===== */
.who{position:relative;z-index:1;text-align:center;color:rgba(255,255,255,.8);font-size:11px;margin:-6px 0 10px;cursor:pointer}
.wrongbar{display:flex;align-items:center;justify-content:center;gap:8px;margin-top:8px;position:relative;z-index:1;font-size:12px;color:rgba(255,255,255,.85)}
.wrongbar span{font-weight:600}
.wrongbar button{padding:4px 12px;border-radius:999px;border:1.5px solid rgba(255,255,255,.35);background:rgba(255,255,255,.12);color:#fff;font-size:12px;cursor:pointer}

/* ===== 模拟测试 ===== */
.tstat{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:18px 0 6px;text-align:center}
.tstat div{background:var(--bg);border-radius:12px;padding:10px 4px}
.tstat b{display:block;font-size:19px;color:var(--primary);font-weight:700}
.tstat span{font-size:11px;color:var(--muted)}
.thist{margin-top:10px;border-top:1px solid var(--border);padding-top:8px}
.thist div{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);padding:3px 2px}
.thist b{color:var(--text)}
.test-head{font-size:19px;font-weight:700;text-align:center;margin-bottom:8px}
.test-intro{font-size:13px;color:var(--muted);line-height:1.8;background:var(--bg);border-radius:12px;padding:12px 14px;margin-bottom:6px}
.test-empty{text-align:center;color:var(--muted);font-size:13px;padding:16px 0}
.test-meta{display:flex;justify-content:space-between;font-size:12px;color:var(--muted);margin-bottom:4px}
.test-input{width:100%;margin-top:16px;padding:12px 14px;border:2px solid var(--border);border-radius:12px;font-size:15px;outline:none;background:var(--bg)}
.test-input:focus{border-color:var(--primary);background:#fff}
.opt.picked{border-color:var(--primary);background:var(--primary-light);box-shadow:0 4px 12px rgba(91,110,245,.15)}
.opt.picked .key{background:var(--primary);color:#fff}
.test-score{text-align:center;font-size:52px;font-weight:800;color:var(--primary);line-height:1.2}
.test-score span{font-size:18px;color:var(--muted);font-weight:600}
.test-sub{text-align:center;font-size:13px;color:var(--muted);margin-bottom:6px}
.tbtnrow{display:flex;gap:10px;margin-top:12px}
.tbtnrow .next-btn{flex:1;width:auto;margin-top:0}
.test-wrong{margin-top:18px;border-top:1px solid var(--border);padding-top:14px}
.test-wrong h4{font-size:14px;margin-bottom:8px}
.test-wrong details{background:var(--bg);border-radius:12px;padding:10px 12px;margin-bottom:8px;font-size:13px}
.test-wrong summary{cursor:pointer;color:var(--primary);font-weight:600}
.test-wrong .sol{margin-top:8px;padding:12px;font-size:13px;line-height:1.8}
@media print{.header,.topicbar{display:none}}
</style>
</head>
<body>
  <div class="app" id="app">
  <div class="header">
    <h1>__TITLE__</h1>
    <div class="who" id="who" title="点击切换学生"></div>
    <div class="modes">
      <button class="mode on" data-m="seq">顺序</button>
      <button class="mode" data-m="rand">随机</button>
      <button class="mode" data-m="wrong">错题本</button>
      <button class="mode" data-m="test">模拟测试</button>
    </div>
    <div class="progress-wrap"><div class="progress-fill" id="bar"></div></div>
    <div class="progress-text" id="ptext">0 / 0</div>
    <div class="wrongbar hidden" id="wrongbar">
      <span id="wrongcount">错题本：0 题</span>
      <button type="button" data-wrong-replay>错题重刷</button>
      <button type="button" data-wrong-reset>重置错题本</button>
    </div>
  </div>
  <div class="topicbar" id="topicbar"></div>
  <div id="list"></div>
</div>
<div class="login-mask hidden" id="login">
  <div class="login-card">
    <h2 id="login-title">欢迎刷题</h2>
    <div class="login-sub">填写姓名和学号，错题本和做题进度会自动保存在这台设备上</div>
    <input id="login-name" placeholder="姓名" maxlength="20" autocomplete="off">
    <input id="login-sid" placeholder="学号" maxlength="30" autocomplete="off">
    <div class="login-err" id="login-err"></div>
    <button type="button" id="login-btn">开始刷题</button>
    <button type="button" id="login-cancel" class="linkbtn hidden">取消，返回当前学生</button>
  </div>
</div>
__KATEX_JS__
<script>
const QUIZ = __QUIZ__;
const BASE = 'quiz_' + QUIZ.title.replace(/[\\/:*?"<>|\s]+/g,'_');
let profile = null;   // 当前学生 {name, sid}
let state = {};       // 按学号持久化的做题记录
const $ = s => document.querySelector(s);
let mode = 'seq', order = [], topicFilter = '', curIdx = 0;
let resetArmed = false, resetTimer = null;
let test = null, testHistory = [];   // 模拟测试：当前测试 / 历史成绩

function loadProfile(){ try{ return JSON.parse(localStorage.getItem(BASE + '_profile') || 'null'); }catch(e){ return null; } }
function stateKey(){ return BASE + '_state_' + (profile ? profile.sid : ''); }
function loadState(){ try{ return JSON.parse(localStorage.getItem(stateKey()) || '{}') || {}; }catch(e){ return {}; } }
function save(){ if(!profile) return; try{ localStorage.setItem(stateKey(), JSON.stringify(state)); }catch(e){} }

function getTopics(){
  const set = new Set();
  QUIZ.questions.forEach(q => { if(q.topic) set.add(q.topic); });
  return [...set];
}
function renderTopicBar(){
  const topics = getTopics();
  const bar = $('#topicbar');
  let html = `<span class="topic ${topicFilter===''?'on':''}" data-t="">全部</span>`;
  topics.forEach(t => {
    html += `<span class="topic ${topicFilter===t?'on':''}" data-t="${esc(t)}">${esc(t)}</span>`;
  });
  bar.innerHTML = html;
}
function buildOrder(){
  let pool = QUIZ.questions;
  if(topicFilter) pool = pool.filter(q => q.topic === topicFilter);
  if(mode === 'wrong'){
    order = pool.filter(q => state[q.id] && state[q.id].wrong).map(q => q.id);
  } else if(mode === 'rand'){
    order = pool.map(q => q.id).sort(() => Math.random() - .5);
  } else {
    order = pool.map(q => q.id);
  }
  curIdx = 0;
}
function qById(id){ return QUIZ.questions.find(q => q.id === id); }

function render(){
  if(mode === 'test'){ renderTest(); return; }
  $('#topicbar').style.display = '';
  const list = $('#list');
  if(!order.length){
    list.innerHTML = '<div class="empty">错题本是空的，先去做几道题吧</div>';
    renderBar(); renderTopicBar();
    return;
  }
  if(curIdx >= order.length) curIdx = 0;
  const q = qById(order[curIdx]);
  // 标记当前题为已访问
  if(!state[q.id]) state[q.id] = {};
  state[q.id].visited = true;
  save();
  list.innerHTML = cardHTML(q);
  renderBar(); renderTopicBar();
  if(window.renderMathInElement){
    document.querySelectorAll('.stem, .sol, .otext').forEach(el => window.renderMathInElement(el, {
      delimiters: [{left:'$$',right:'$$',display:true},{left:'$',right:'$',display:false}]
    }));
  }
}
function cardHTML(q){
  const st = state[q.id] || {};
  const flipped = st.seen || st.picked;
  let body = '';
  if(q.type === 'choice'){
    if(!flipped){
      const opts = q.options.map(o => {
        return `<div class="opt" data-q="${q.id}" data-k="${o.key}"><div class="key">${o.key}</div><div class="otext">${esc(o.text)}</div></div>`;
      }).join('');
      body = `<div class="opts">${opts}</div>`;
    } else {
      const ans = String(q.answer||'').trim().toUpperCase().replace(/[^A-H]/g,'');
      const opts = q.options.map(o => {
          let cls = 'opt';
          if(ans.includes(o.key)) cls += ' right';
          else if(st.picked && st.picked.includes(o.key)) cls += ' wrong';
          return `<div class="${cls}"><div class="key">${o.key}</div><div class="otext">${esc(o.text)}</div></div>`;
      }).join('');
      const right = st.picked && ans.length > 0 && ans.split('').every(k => st.picked.includes(k)) && st.picked.length === ans.length;
      body = `<div class="opts">${opts}</div>`;
      body += `<div class="answer"><div class="ah ${right?'ok':'no'}">${right?'回答正确':'回答错误'}</div>${q.solution?`<div class="sol">${esc(q.solution)}</div>`:''}</div>`;
    }
  } else if(q.type === 'judge'){
    if(!flipped){
      body = `<div class="opts" style="flex-direction:row;gap:12px">
        <button class="opt" data-q="${q.id}" data-k="true" style="justify-content:center;font-size:15px">正确</button>
        <button class="opt" data-q="${q.id}" data-k="false" style="justify-content:center;font-size:15px">错误</button>
      </div>`;
    } else {
      const rightAns = String(q.answer) === 'true';
      const picked = st.picked || '';
      const right = picked === String(rightAns);
      const btnCls = (val, label) => {
        let cls = 'opt';
        if(picked === val){ cls += String(rightAns) === val ? ' right' : ' wrong'; }
        else if(val === String(rightAns)){ cls += ' right'; }
        return `<button class="${cls}" style="justify-content:center;font-size:15px">${label}</button>`;
      };
      body = `<div class="opts" style="flex-direction:row;gap:12px">${btnCls('true','正确')}${btnCls('false','错误')}</div>`;
      body += `<div class="answer"><div class="ah ${right?'ok':'no'}">${right?'回答正确':'回答错误'}</div>${q.solution?`<div class="sol">${esc(q.solution)}</div>`:''}</div>`;
    }
  } else {
    if(!flipped){
      body = `<button class="flip-btn" data-flip="${q.id}">点击查看答案</button>`;
    } else {
      body = `<div class="answer"><div class="ah ok">解答</div><div class="sol">${esc(q.solution)}</div></div>
        <div class="self"><button class="ok" data-self="1" data-q="${q.id}">做出来了</button><button class="no ${st.self===0?'on':''}" data-self="0" data-q="${q.id}">没做出来</button></div>`;
    }
  }
  const nextLabel = curIdx < order.length - 1 ? '下一题' : '完成';
  const prevLabel = curIdx > 0 ? '上一题' : '';
  return `<div class="qcard">
    <div class="qhead"><span class="tag ${q.type}">${({judge:'判断',choice:'选择',fill:'填空',calc:'计算',comp:'综合',card:'计算/证明'})[q.type]||'选择'}</span></div>
    <div class="stem">${mdToHtml(q.stem)}</div>
    ${body}
    ${prevLabel ? `<button class="next-btn ghost" data-prev style="margin-bottom:10px">${prevLabel}</button>` : ''}
    <button class="next-btn" data-next>${nextLabel}</button>
  </div>`;
}
function esc(s){ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
function escA(s){ return esc(s).replace(/"/g,'&quot;'); }
function mdToHtml(s){
  return s.split(/\n{2,}/).map(p => `<p>${esc(p).replace(/\n/g,'<br>')}</p>`).join('');
}
function renderBar(){
  const total = order.length;
  const done = order.filter(id => state[id] && (state[id].seen || state[id].picked || state[id].visited)).length;
  $('#bar').style.width = (total ? done/total*100 : 0) + '%';
  $('#ptext').textContent = done + ' / ' + total;
  updateWrongBar();
}
function updateWrongBar(){
  const bar = $('#wrongbar');
  if(mode !== 'wrong'){ bar.classList.add('hidden'); return; }
  const n = QUIZ.questions.filter(q => state[q.id] && state[q.id].wrong).length;
  bar.classList.remove('hidden');
  $('#wrongcount').textContent = '错题本：' + n + ' 题';
  bar.querySelectorAll('button').forEach(b => { b.style.display = n ? '' : 'none'; });
}

document.addEventListener('click', e => {
  const t = e.target.closest('[data-q],[data-flip],[data-self],[data-next],[data-prev],[data-m],[data-t],[data-wrong-replay],[data-wrong-reset],[data-test-start],[data-test-again],[data-test-home],[data-test-pick],[data-test-reveal],[data-test-self],[data-test-prev],[data-test-next],[data-test-submit]');
  if(!t) return;
  if(t.dataset.t !== undefined){
    topicFilter = t.dataset.t;
    buildOrder(); render(); return;
  }
  if(t.dataset.m){
    mode = t.dataset.m;
    document.querySelectorAll('.mode').forEach(b => b.classList.toggle('on', b.dataset.m === mode));
    buildOrder(); render(); return;
  }
  if(t.dataset.flip){
    const id = t.dataset.flip;
    if(!state[id]) state[id] = {};
    state[id].seen = true;
    save(); render(); return;
  }
  if(t.dataset.self !== undefined){
    const id = t.dataset.q, v = t.dataset.self === '1';
    if(!state[id]) state[id] = {};
    state[id].seen = true;
    state[id].self = v ? 1 : 0;
    state[id].wrong = v ? false : true;
    save(); render(); return;
  }
  if(t.dataset.k){
    const id = t.dataset.q, k = t.dataset.k;
    if(!state[id]) state[id] = {};
    const q = qById(id);
    if(q.type === 'judge'){
      state[id].picked = k;
      state[id].wrong = (String(q.answer) !== k);
      state[id].seen = true;
    } else {
      const ans = String(q.answer||'').trim().toUpperCase().replace(/[^A-H]/,'');
      const picked = state[id].picked || [];
      const idx = picked.indexOf(k);
      if(idx >= 0) picked.splice(idx,1); else picked.push(k);
      state[id].picked = picked;
      state[id].wrong = !ans.split('').every(x => picked.includes(x)) || picked.length !== ans.length;
      state[id].seen = true;
    }
    save(); render(); return;
  }
  if(t.dataset.wrongReplay !== undefined){
    // 错题重刷：清掉错题的作答状态重新做（wrong 标记保留，做对了才移出错题本）
    QUIZ.questions.forEach(q => {
      const s = state[q.id];
      if(s && s.wrong){ delete s.seen; delete s.picked; delete s.self; }
    });
    save(); buildOrder(); curIdx = 0; render(); return;
  }
  if(t.dataset.wrongReset !== undefined){
    // 重置错题本：二次确认
    if(!resetArmed){
      resetArmed = true;
      t.textContent = '再点一次确认';
      clearTimeout(resetTimer);
      resetTimer = setTimeout(() => { resetArmed = false; const b = document.querySelector('[data-wrong-reset]'); if(b) b.textContent = '重置错题本'; }, 4000);
      return;
    }
    resetArmed = false; clearTimeout(resetTimer);
    t.textContent = '重置错题本';
    QUIZ.questions.forEach(q => { if(state[q.id]) state[q.id].wrong = false; });
    save(); buildOrder(); curIdx = 0; render(); return;
  }
  if(t.dataset.testStart !== undefined || t.dataset.testAgain !== undefined){ startTest(); return; }
  if(t.dataset.testHome !== undefined){ test = null; renderTest(); return; }
  if(t.dataset.testPick !== undefined){
    if(!test || test.submitted) return;
    const id = test.qids[test.idx];
    if(!test.answers[id]) test.answers[id] = {};
    test.answers[id].picked = t.dataset.testPick;
    renderTest(); return;
  }
  if(t.dataset.testReveal !== undefined){
    if(!test || test.submitted) return;
    const id = test.qids[test.idx];
    if(!test.answers[id]) test.answers[id] = {};
    test.answers[id].revealed = true;
    renderTest(); return;
  }
  if(t.dataset.testSelf !== undefined){
    if(!test || test.submitted) return;
    const id = test.qids[test.idx];
    if(!test.answers[id]) test.answers[id] = {};
    test.answers[id].self = t.dataset.testSelf === '1' ? 1 : 0;
    renderTest(); return;
  }
  if(t.dataset.testPrev !== undefined){
    if(test && test.idx > 0){ test.idx--; renderTest(); } return;
  }
  if(t.dataset.testNext !== undefined){
    if(test && test.idx < test.qids.length - 1){ test.idx++; renderTest(); } return;
  }
  if(t.dataset.testSubmit !== undefined){ submitTest(); return; }
  if(t.dataset.prev !== undefined){
    curIdx = Math.max(0, curIdx - 1);
    render(); return;
  }
  if(t.dataset.next !== undefined){
    curIdx++;
    if(curIdx >= order.length){
      if(mode === 'wrong'){
        const stillWrong = order.filter(id => state[id] && state[id].wrong);
        if(stillWrong.length){
          order = stillWrong;
          curIdx = 0;
          render();
          return;
        }
      }
      $('#list').innerHTML = '<div class="empty">全部做完了！<br>可以切换知识点或错题本再练</div>';
      renderBar(); renderTopicBar();
      return;
    }
    render(); return;
  }
});

document.addEventListener('input', e => {
  if(e.target && e.target.id === 'test-input' && test && !test.submitted){
    const id = test.qids[test.idx];
    if(!test.answers[id]) test.answers[id] = {};
    test.answers[id].text = e.target.value;
  }
});

// ===== 模拟测试：从题库随机抽选择+填空 =====
const TEST_CFG = { nChoice: 20, nFill: 10, pChoice: 3, pFill: 4, full: 100 };
function testPts(q){ return q.type === 'choice' ? TEST_CFG.pChoice : TEST_CFG.pFill; }
function testsKey(){ return BASE + '_tests_' + (profile ? profile.sid : ''); }
function loadTests(){ try{ return JSON.parse(localStorage.getItem(testsKey()) || '[]') || []; }catch(e){ return []; } }
function saveTests(){ if(!profile) return; try{ localStorage.setItem(testsKey(), JSON.stringify(testHistory)); }catch(e){} }
function shuffleArr(a){ for(let i=a.length-1;i>0;i--){ const j=Math.floor(Math.random()*(i+1)); [a[i],a[j]]=[a[j],a[i]]; } return a; }
function fmtTime(ts){ const d = new Date(ts); const p = n => String(n).padStart(2,'0'); return (d.getMonth()+1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()); }
function testStats(){
  const n = testHistory.length;
  if(!n) return null;
  const scores = testHistory.map(t => Number(t.score) || 0);
  const avg = Math.round(scores.reduce((a,b) => a + b, 0) / n * 10) / 10;
  return { n, avg, max: Math.max(...scores), min: Math.min(...scores) };
}
function statsHTML(){
  const st = testStats();
  if(!st) return '<div class="test-empty">还没有测试记录，开始第一次模拟测试吧</div>';
  const hist = testHistory.slice(-8).reverse().map(t => `<div><span>${fmtTime(t.ts)}</span><b>${t.score} 分</b></div>`).join('');
  return `<div class="tstat"><div><b>${st.n}</b><span>测试次数</span></div><div><b>${st.avg}</b><span>平均分</span></div><div><b>${st.max}</b><span>最高分</span></div><div><b>${st.min}</b><span>最低分</span></div></div><div class="thist">${hist}</div>`;
}
function renderTest(){
  $('#topicbar').style.display = 'none';
  if(test && !test.submitted){ renderTestQuestion(); return; }
  if(test && test.submitted){ renderTestResult(); return; }
  renderTestHome();
}
function renderTestHome(){
  $('#list').innerHTML = `<div class="qcard">
    <div class="test-head">模拟测试</div>
    <div class="test-intro">从题库随机抽 30 题：<b>单项选择题 20 题</b>（每题 3 分）+ <b>填空题 10 题</b>（每题 4 分），满分 100 分。<br>填空题查看参考答案后自己判定对错（未自评按答错计）。交卷后给出成绩，错题自动加入错题本，成绩计入下方统计。</div>
    <button class="next-btn" data-test-start>开始测试</button>
    ${statsHTML()}
  </div>`;
  $('#bar').style.width = '0%'; $('#ptext').textContent = '模拟测试';
}
function startTest(){
  const choices = shuffleArr(QUIZ.questions.filter(q => q.type === 'choice').map(q => q.id));
  const fills = shuffleArr(QUIZ.questions.filter(q => q.type === 'fill').map(q => q.id));
  const ids = choices.slice(0, TEST_CFG.nChoice).concat(fills.slice(0, TEST_CFG.nFill));
  test = { qids: ids, idx: 0, answers: {}, submitted: false, result: null };
  renderTest();
}
function renderTestQuestion(){
  const total = test.qids.length;
  const id = test.qids[test.idx];
  const q = qById(id);
  const a = test.answers[id] || {};
  const isLast = test.idx === total - 1;
  const pts = testPts(q);
  let body = '';
  if(q.type === 'choice'){
    const opts = q.options.map(o => `<div class="opt ${a.picked === o.key ? 'picked' : ''}" data-test-pick="${o.key}"><div class="key">${o.key}</div><div class="otext">${esc(o.text)}</div></div>`).join('');
    body = `<div class="opts">${opts}</div>`;
  } else {
    body = `<input id="test-input" class="test-input" placeholder="在这里写下你的答案（可以留空）" value="${escA(a.text || '')}">
      ${a.revealed ? `<div class="answer"><div class="ah ok">参考答案</div><div class="sol">${esc(q.solution)}</div></div>
      <div class="self"><button class="ok ${a.self === 1 ? 'on' : ''}" data-test-self="1">答对了 +${pts}</button><button class="no ${a.self === 0 ? 'on' : ''}" data-test-self="0">答错了 0</button></div>` : `<button class="flip-btn" data-test-reveal>查看参考答案并自评</button>`}`;
  }
  $('#list').innerHTML = `<div class="qcard">
    <div class="test-meta"><span>第 ${test.idx + 1} / ${total} 题</span><span>${q.type === 'choice' ? '选择题' : '填空题'} · ${pts} 分</span></div>
    <div class="stem">${mdToHtml(q.stem)}</div>
    ${body}
    <div class="tbtnrow">
      ${test.idx > 0 ? `<button class="next-btn ghost" data-test-prev>上一题</button>` : ''}
      ${isLast ? `<button class="next-btn" data-test-submit>交卷</button>` : `<button class="next-btn" data-test-next>下一题</button>`}
    </div>
  </div>`;
  $('#bar').style.width = Math.round((test.idx + 1) / total * 100) + '%';
  $('#ptext').textContent = `模拟测试 ${test.idx + 1} / ${total}`;
}
function submitTest(){
  if(!test || test.submitted) return;
  let score = 0, correct = 0, wrong = [];
  for(const id of test.qids){
    const q = qById(id);
    const a = test.answers[id] || {};
    let ok = false;
    if(q.type === 'choice'){
      ok = String(a.picked || '').toUpperCase() === String(q.answer || '').trim().toUpperCase();
      if(!state[id]) state[id] = {};
      state[id].seen = true;
      state[id].picked = a.picked ? [a.picked] : [];
      state[id].wrong = !ok;
    } else {
      ok = a.self === 1;
      if(!state[id]) state[id] = {};
      state[id].seen = true;
      state[id].self = ok ? 1 : 0;
      state[id].wrong = !ok;
    }
    if(ok){ score += testPts(q); correct += 1; } else wrong.push(id);
  }
  test.submitted = true;
  test.result = { score, full: TEST_CFG.full, correct, total: test.qids.length, wrong };
  testHistory.push({ ts: Date.now(), score, full: TEST_CFG.full, correct, total: test.qids.length });
  saveTests(); save();
  renderTest();
}
function renderTestResult(){
  const r = test.result;
  const wrongs = test.qids.filter(id => r.wrong.includes(id));
  const wrongHtml = wrongs.length ? `<div class="test-wrong"><h4>错题回顾（${wrongs.length} 题，已加入错题本）</h4>` + wrongs.map(id => {
      const q = qById(id); const a = test.answers[id] || {};
      const mine = q.type === 'choice' ? `你的答案：${a.picked || '未答'} · 正确答案：${String(q.answer).toUpperCase()}` : `自评：${a.self === 1 ? '答对' : '答错'}`;
      return `<details><summary>${q.type === 'choice' ? '选择题' : '填空题'} · ${mine}</summary><div class="stem" style="margin-top:8px;font-size:14px">${mdToHtml(q.stem)}</div><div class="sol">${esc(q.solution)}</div></details>`;
    }).join('') + '</div>' : '';
  $('#list').innerHTML = `<div class="qcard">
    <div class="test-score">${r.score}<span> / ${r.full}</span></div>
    <div class="test-sub">答对 ${r.correct} / ${r.total} 题${wrongs.length ? ' · 错题已加入错题本' : ' · 全部答对！'}</div>
    ${statsHTML()}
    <button class="next-btn" data-test-again>再测一次</button>
    <div class="tbtnrow">
      <button class="next-btn ghost" data-test-home>返回测试首页</button>
      <button class="next-btn ghost" data-m="wrong">去错题本</button>
    </div>
    ${wrongHtml}
  </div>`;
  $('#bar').style.width = '100%'; $('#ptext').textContent = `模拟测试成绩 ${r.score} / ${r.full}`;
}

// ===== 本地登录（姓名 + 学号，数据按学号存本机） ===== 
function updateWho(){ $('#who').textContent = profile ? (profile.name + ' · ' + profile.sid + '　切换学生') : ''; }
function startApp(){
  $('#login').classList.add('hidden');
  $('#app').classList.remove('hidden');
  updateWho();
  buildOrder(); render();
}
function showLogin(switching){
  $('#app').classList.add('hidden');
  $('#login').classList.remove('hidden');
  $('#login-title').textContent = switching ? '切换学生' : '欢迎刷题';
  $('#login-name').value = switching && profile ? profile.name : '';
  $('#login-sid').value = switching && profile ? profile.sid : '';
  $('#login-cancel').classList.toggle('hidden', !switching);
  $('#login-err').textContent = switching ? '输入另一位同学的姓名和学号即可切换' : '';
}
function doLogin(){
  const name = $('#login-name').value.trim();
  const sid = $('#login-sid').value.trim();
  if(!name){ $('#login-err').textContent = '请填写姓名'; return; }
  if(!sid){ $('#login-err').textContent = '请填写学号'; return; }
  $('#login-err').textContent = '';
  profile = { name, sid };
  try{ localStorage.setItem(BASE + '_profile', JSON.stringify(profile)); }catch(e){}
  state = loadState();
  test = null; testHistory = loadTests();
  mode = 'seq'; topicFilter = '';
  document.querySelectorAll('.mode').forEach(b => b.classList.toggle('on', b.dataset.m === 'seq'));
  startApp();
}
document.getElementById('login-btn').addEventListener('click', doLogin);
['login-name','login-sid'].forEach(id => document.getElementById(id).addEventListener('keydown', e => { if(e.key === 'Enter') doLogin(); }));
document.getElementById('login-cancel').addEventListener('click', () => { $('#login').classList.add('hidden'); $('#app').classList.remove('hidden'); });
document.getElementById('who').addEventListener('click', () => { if(profile) showLogin(true); });

profile = loadProfile();
if(profile && profile.name && profile.sid){ state = loadState(); testHistory = loadTests(); startApp(); }
else { showLogin(false); }
</script>
</body>
</html>'''

def generate(md_path, out_path):
    md_text = pathlib.Path(md_path).read_text(encoding='utf-8')
    data = parse_markdown(md_text)
    if not data['questions']:
        print('未解析到题目，请检查题库格式'); sys.exit(1)
    quiz_js = json.dumps(data, ensure_ascii=False)
    katex_css, katex_js, katex_ar = _load_katex()
    if katex_css:
        # 内嵌 KaTeX（离线可用）
        katex_inline = katex_css  # 模板里已有 <style> 标签
        katex_js_inline = f'<script>{katex_js}</script>\n<script>{katex_ar}</script>'
    else:
        # 回退到 CDN
        katex_inline = '<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.css">'
        katex_js_inline = ('<script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/katex.min.js"></script>\n'
                           '<script src="https://cdn.jsdelivr.net/npm/katex@0.16.11/dist/contrib/auto-render.min.js"></script>')
    page = (PAGE_TMPL
            .replace('__TITLE__', html.escape(data['title']))
            .replace('__QUIZ__', quiz_js)
            .replace('__KATEX_CSS__', katex_inline)
            .replace('__KATEX_JS__', katex_js_inline))
    pathlib.Path(out_path).write_text(page, encoding='utf-8')
    print(f'已生成：{out_path}（{len(data["questions"])} 题）')

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('input'); ap.add_argument('-o', '--out')
    a = ap.parse_args()
    out = a.out or re.sub(r'\.md$', '_刷题页.html', a.input)
    generate(a.input, out)