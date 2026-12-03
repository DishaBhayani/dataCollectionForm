/* Results screen for the social discernment study.
 *
 * FIAResults.render(container, ctx) draws the participant's results after they submit:
 *   - a summary header,
 *   - three take-aways (strength, skill to build next, what to try),
 *   - the five 1-5 ratings, each opening to show what the level means and the next step,
 *   - the story clue by clue (which keyed passages the participant's highlights covered).
 *
 * ctx = {
 *   measures:    {m1,m2,m3,m6,m7}  from the scoring script. A number (3), a list as text ("3;4"),
 *                "NF" / "Not explained" (no explanation of why was given), or null (not scored).
 *   detail:      optional {m1:[{level,quote}], m3:{level,quote}, ...}  quotes, when the script sends them.
 *   paragraphs:  the story paragraphs as shown on the page.
 *   clues:       [{id, quote, group:'move'|'her'|'context', tip}]  the keyed passages for this story.
 *   highlights:  [{quote, explanation}]  what the participant highlighted and wrote.
 *   prediction:  the participant's own prediction text.
 *   elapsed:     time spent, already formatted ("6:40").
 *   showExamples:true to show the rubric's example answers (they are written for this story).
 * }
 *
 * Rating wording follows FIA's Social Discernment Scoring Package (five-level rubrics for measures
 * 1, 2, 3, 6 and 7). Measure 4 (clues highlighted) is a raw count, shown as "clues found" and never as
 * a level. Measure 5 (feelings towards the characters) is qualitative and is not shown here.
 * There is no total score and no reader "type": the package says not to average these, and its review
 * notes say not to assign a reader a type from one story.
 */
(function () {
  'use strict';

  var MEASURES = [
    { key: 'm3', title: 'Connecting the dots', sub: 'Patterns you noticed',
      ask: 'Name a second pattern, then ask how the two fit together. Where might they lead?',
      levels: [
        { name: 'No relevant pattern', desc: 'Describes events without identifying a relevant pattern, or reads the pressure entirely as care.',
          ex: 'He likes planning weekends for them. It’s thoughtful.' },
        { name: 'A general label', desc: 'Gives an overall impression, such as “manipulative”, without saying what kind of control.',
          ex: 'He seems manipulative.' },
        { name: 'One pattern', desc: 'Identifies one specific pattern in the story. Several clues can support that one pattern.',
          ex: 'He asks about her weekend, looks disappointed when she has plans, and now she checks with him first. He’s gaining a say over who she sees.' },
        { name: 'Several patterns', desc: 'Identifies at least two distinct patterns.',
          ex: 'He’s gaining a say over who she sees at weekends. He also keeps suggesting changes to her clothes, and he does it through compliments.' },
        { name: 'Patterns combined in a prediction', desc: 'Brings distinct patterns together to predict where the relationship may be heading.',
          ex: 'He’s gaining a say over her weekends, and his compliments keep steering her towards clothes he prefers. I think she’ll start anticipating what he likes when she makes everyday choices, even before he says anything.' }
      ] },
    { key: 'm1', title: 'How you explained the partner’s behaviour', sub: 'Where you located the cause',
      ask: 'After you describe what he does, add one sentence on what it gets him and how it works on her.',
      levels: [
        { name: 'Gender or biology', desc: 'Treats the behaviour as an inherent feature of a sex or gender.',
          ex: 'Men are naturally territorial. Of course he wants to know where she’ll be.' },
        { name: 'Personal history or distress', desc: 'Explains it through something the partner has suffered or struggles with, such as past betrayal or insecurity, and stops there.',
          ex: 'Maybe someone cheated on him before. Knowing her plans makes him feel safer.' },
        { name: 'Personality or attachment style', desc: 'Recognises a dynamic and attributes it to a personality type, trait or attachment style.',
          ex: 'He keeps drawing her away from her friends. I think he’s narcissistic and needs to be the centre of her attention.' },
        { name: 'Tactics and their effects', desc: 'Identifies a specific move, explains how it works and shows what the partner gains.',
          ex: 'He calls dinner with her friends a wasted night. Now she has to defend a plan she’s already made. He gets the evening with her without ever asking her to cancel.' },
        { name: 'Social and structural power', desc: 'Explains how a social expectation, institution or unequal access to resources gives the partner’s behaviour leverage.',
          ex: 'His surprises can look like romance because taking charge of a date is something men often get praised for. He also knows Boston and she’s still finding her people. When his plans keep winning, he gets more say over her weekends and she loses chances to build a life there of her own.' }
      ] },
    { key: 'm2', title: 'How you explained the narrator’s response', sub: 'Why she goes along',
      ask: 'Ask what she gets from going along, and what saying no might cost her.',
      levels: [
        { name: 'Gender or nature', desc: 'Treats her response as an inherent feature of her sex or gender.',
          ex: 'Women naturally put relationships first. Of course she changes her plans for him.' },
        { name: 'Character or judgement', desc: 'Explains the choice through a supposed failing in her, such as weakness, naivety or poor judgement.',
          ex: 'She changes her plans because she’s too weak to stick to them.' },
        { name: 'Wants and needs', desc: 'Identifies something she values that makes the choice understandable from her point of view.',
          ex: 'She likes the surprises, and Boston feels less lonely when she’s with him. I can see why she’d want to go.' },
        { name: 'How the choice is shaped', desc: 'Explains how the partner’s words or actions change what the options mean to her, so the choice can feel like her own.',
          ex: 'He’s already planned something exciting. Now dinner with her friends feels like passing up a better evening. By the time she cancels, it feels like her idea.' },
        { name: 'The cost of saying no', desc: 'Does what level 4 does and names a specific cost she may expect if she keeps her plans, such as seeming ungrateful or risking a valued connection.',
          ex: 'Once he’s planned the evening and looks disappointed, keeping her dinner plans means being the one who lets him down. She’s new to Boston and enjoys feeling close to him. She can want to see her friends and still feel she has something to lose by saying so.' }
      ] },
    { key: 'm6', title: 'How you reasoned', sub: 'How far you followed cause and effect',
      ask: 'After each thing you say happens, add: and then what happens because of that?',
      levels: [
        { name: 'Observations only', desc: 'Describes events or predicts an outcome without stating how one leads to the other.',
          ex: 'He looks disappointed. She changes her plans.' },
        { name: 'One causal link', desc: 'Explains how one thing leads to another.',
          ex: 'She changes her plans because she doesn’t want to disappoint him.' },
        { name: 'Two causal links', desc: 'Gives a chain of two links, or two separate causal connections.',
          ex: 'His disappointment makes her feel guilty about keeping her plans. To avoid feeling that way again, she starts checking with him before she says yes.' },
        { name: 'Extended reasoning', desc: 'Develops one chain of at least three distinct links, or gives three separate causal explanations. Rephrasing a link counts once.',
          ex: 'His disappointment makes her feel guilty. To avoid that feeling, she checks with him before accepting invitations. That gives him a say in plans she used to make herself.' },
        { name: 'Interacting causes', desc: 'Traces two or more causal paths and explains how they reinforce each other or combine to produce an outcome.',
          ex: 'When she gives up dinner with friends to avoid disappointing him, she loses a chance to build friendships in Boston. His outings also make the city feel less lonely. With fewer connections of her own, those outings may matter even more to her, which could make the next invitation from him harder to turn down.' }
      ] },
    { key: 'm7', title: 'Circumstances and culture', sub: 'Using the setting to explain what happens',
      ask: 'Ask what in her life (a new city, her studies, her friendships) makes this move land harder on her.',
      levels: [
        { name: 'Circumstances unused', desc: 'Offers an explanation that could apply to almost anyone in the relationship.',
          ex: 'She changes her plans because she likes him and wants to spend time with him.' },
        { name: 'Circumstances noticed', desc: 'Picks out relevant details about either person’s life.',
          ex: 'She moved from Mumbai to Boston for grad school. Ryan works in tech and knows the city well.' },
        { name: 'Used to explain her experience', desc: 'Connects details about their lives to explain what she might find appealing, reassuring or uncomfortable.',
          ex: 'She’s figuring out her classes and her commute in a new city. I can see why it feels good to spend a Saturday with someone who knows where to go and has already planned everything.' },
        { name: 'Linked to a specific move', desc: 'Explains why a particular move carries weight for her, given her circumstances.',
          ex: 'She wants this safety net of attention, especially with her being far from family. He’s also isolating her from her social life.' },
        { name: 'Systemic power recognised', desc: 'Brings several circumstances together to explain an underlying difference in power, showing whose choices others are used to accommodating.',
          ex: '…If he’s used to people following his lead, and she’s used to being seen as ungrateful when she declines, he can feel generous planning the weekend while she feels she has to go. We already see her checking with him before she says yes to anyone else.' }
      ] }
  ];

  var GROUPS = {
    move: { label: 'What he does or says', dot: '#8A4FB0', bg: '#EBDCF2' },
    her: { label: 'How she reads it', dot: '#D06A24', bg: '#F9DEC9' },
    context: { label: 'Circumstances and power', dot: '#7F8F2A', bg: '#E4EAC3' }
  };

  var ICONS = {
    strength: '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3l2.6 5.6 6.1.7-4.5 4.2 1.2 6L12 16.6 6.6 19.5l1.2-6L3.3 9.3l6.1-.7z"/></svg>',
    next: '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18l6-6 4 4 6-8"/><path d="M15 8h5v5"/></svg>',
    try: '<svg aria-hidden="true" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6"/><path d="M12 17.5h.01"/></svg>'
  };

  var CHEV = '<svg aria-hidden="true" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>';

  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }

  /* Same normalisation the scoring pipeline uses for every text comparison. */
  function norm(text) {
    var t = String(text).toLowerCase().replace(/[‘’]/g, "'").replace(/[“”]/g, '"').replace(/'/g, '');
    return t.replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
  }

  /* One rating value from the scoring script -> {levels:[1-5], nf, missing}. */
  function parseValue(v) {
    if (v === null || v === undefined || v === '') return { levels: [], nf: false, missing: true };
    if (typeof v === 'number') return { levels: v >= 1 && v <= 5 ? [v] : [], nf: false, missing: !(v >= 1 && v <= 5) };
    var parts = String(v).split(';').map(function (s) { return s.trim(); });
    var levels = parts.map(function (s) { return parseInt(s, 10); }).filter(function (n) { return n >= 1 && n <= 5; });
    if (levels.length) return { levels: levels, nf: false, missing: false };
    var nf = parts.some(function (s) { return /^(nf|not explained)$/i.test(s); });
    return { levels: [], nf: nf, missing: !nf };
  }

  /* Clue coverage, per the scoring package: a highlight inside a keyed passage counts, and so does one
     that contains it. Each clue counts once. */
  function coverage(clues, highlights) {
    var hs = highlights.map(function (h) { return norm(h.quote || ''); }).filter(Boolean);
    return clues.map(function (c) {
      var nq = norm(c.quote);
      return !!nq && hs.some(function (h) { return h.indexOf(nq) !== -1 || nq.indexOf(h) !== -1; });
    });
  }

  function blocks(n) {
    var h = '';
    for (var i = 1; i <= 5; i++) h += '<span' + (i <= n ? ' class="on"' : '') + '></span>';
    return h;
  }

  function maxLevel(p) { return p.levels.length ? Math.max.apply(null, p.levels) : 0; }

  function render(container, ctx) {
    var measures = ctx.measures || {};
    var detail = ctx.detail || {};
    var clues = ctx.clues || [];
    var got = coverage(clues, ctx.highlights || []);
    var found = got.filter(Boolean).length;

    var rows = MEASURES.map(function (m) {
      return { m: m, p: parseValue(measures[m.key]) };
    });
    var scored = rows.filter(function (r) { return !r.p.missing; });
    var state = { open: scored.length ? scored[0].m.key : null, clue: null };

    /* ---------- take-aways ---------- */
    var best = null;
    scored.forEach(function (r) { if (maxLevel(r.p) >= 3 && (!best || maxLevel(r.p) > maxLevel(best.p))) best = r; });
    var next = null;
    scored.forEach(function (r) { if (!next || maxLevel(r.p) < maxLevel(next.p)) next = r; });
    if (next && maxLevel(next.p) === 5) next = null;

    var strength;
    if (best) {
      var bl = maxLevel(best.p), bd = best.m.levels[bl - 1];
      strength = { title: best.m.title + ': ' + bd.name, text: 'You reached level ' + bl + ' of 5 here. ' + bd.desc };
    } else if (found > 0) {
      strength = { title: 'You found clues in the story', text: 'Your highlights cover ' + found + ' of the ' + clues.length + ' passages that carry signals in this story.' };
    } else {
      strength = { title: 'You gave your own reading', text: 'Your answers are a starting point. The ratings below show what each step up looks like.' };
    }
    var nextCard, tryCard;
    if (next) {
      var nl = maxLevel(next.p), nxt = next.m.levels[nl];   // level nl+1 sits at index nl
      nextCard = { title: next.m.title, text: next.p.nf
        ? 'You described what happens but not why, so this one couldn’t be placed on the scale. Offering a reason is the first step.'
        : 'To reach level ' + (nl + 1) + ' (' + nxt.name + '): ' + nxt.desc };
      tryCard = { title: 'One thing to add', text: next.m.ask };
    } else {
      nextCard = { title: scored.length ? 'You reached the top of every scale' : 'Ratings unavailable', text: scored.length ? 'You reached level 5 on each rating this story can show.' : 'We couldn’t score your answer this time. Your response was still saved.' };
      tryCard = { title: 'A new story', text: 'Try a different story, and notice whether the same patterns show up.' };
    }

    /* A line of the participant's own words, from their longest comment (or their prediction). */
    var words = (ctx.highlights || []).map(function (h) { return h.explanation || ''; }).filter(function (t) { return t.length >= 40; });
    words.sort(function (a, b) { return b.length - a.length; });
    var quote = words[0] ? { text: words[0], cap: 'From one of your comments on a highlight' }
      : (ctx.prediction && ctx.prediction.length >= 40 ? { text: ctx.prediction, cap: 'From your prediction' } : null);

    var tagline = scored.length && best
      ? 'Your strongest rating was ' + best.m.title.toLowerCase() + '.'
      : found > 0 ? 'You highlighted ' + found + ' of the ' + clues.length + ' key passages.' : 'Here is how your reading looks against the rubric.';

    var chips = [];
    if (ctx.elapsed) chips.push(ctx.elapsed + ' spent');
    chips.push((ctx.highlights || []).length + ' highlight' + ((ctx.highlights || []).length === 1 ? '' : 's'));
    if (clues.length) chips.push(found + ' of ' + clues.length + ' clues found');

    /* ---------- markup ---------- */
    var html = '';
    html += '<section class="res-hero"><span class="res-kicker">Your reading of the story</span><h2 class="res-h1">Your results</h2>' +
      '<p class="res-tag">' + esc(tagline) + '</p><div class="res-chips">' + chips.map(function (c) { return '<span class="res-chip">' + esc(c) + '</span>'; }).join('') + '</div>' +
      '<p class="res-note">A snapshot of one response to one story, not a personality type. Ratings are produced automatically by an AI reader following FIA’s rubric, so they can be wrong.</p></section>';

    html += '<section class="res-sec"><h3 class="res-h2">Three things to take away</h3><div class="res-cards">' +
      card('strength', 'Your strongest rating', strength.title, strength.text) +
      card('next', 'Skill to build next', nextCard.title, nextCard.text) +
      card('try', 'Try this next time', tryCard.title, tryCard.text) + '</div>';
    if (quote) html += '<figure class="res-quote"><span class="res-qm" aria-hidden="true">“</span><blockquote>' + esc(quote.text) + '</blockquote><figcaption>' + esc(quote.cap) + '</figcaption></figure>';
    html += '</section>';

    html += '<section class="res-sec"><div class="res-sechead"><h3 class="res-h2">Your ratings, explained</h3><p>Each rating uses the same five-level rubric for every reader. Open one to see what your level means and what the next step looks like. There is no total score.</p></div><div class="res-list" id="res-list"></div></section>';

    if (clues.length) {
      html += '<section class="res-sec"><div class="res-sechead"><h3 class="res-h2">The story, clue by clue</h3><p>Every coloured phrase is a clue in FIA’s key. Underlined phrases are ones your highlights covered. Select any clue to see why it’s there.</p></div>' +
        '<div class="res-legend" id="res-legend"></div><div class="res-storygrid"><div class="res-story" id="res-story"></div><aside class="res-side" id="res-side" aria-live="polite"></aside></div></section>';
    }
    html += '<section class="res-cta" aria-labelledby="res-cta-h"><div class="res-cta-main"><span class="res-cta-kicker">Keep building</span>' +
      '<h3 id="res-cta-h">Social discernment is a skill. You can get better at it.</h3>' +
      '<p>Practise pointing to the exact words or actions that stood out, and noticing when several small moments start to form a pattern. Over time, that gives you clearer words for what feels off, and more time to act while your options are still open.</p>' +
      (ctx.workshopUrl ? '<div class="res-btns"><a class="res-btn" href="' + esc(ctx.workshopUrl) + '">Join an FIA workshop</a></div>' : '') +
      '</div></section>';
    html += '<footer class="res-foot"><div><b>About these ratings</b><span>They describe one response to one story, scored against a rubric FIA is still developing. They are not a psychological test and don’t describe how you think in general.</span></div>' +
      '<div><b>About FIA</b><span>FIA teaches social discernment to women and girls: spotting subtle coercion, deception and wider patterns of inequality. We read relationships through equality and mutuality: does what one person asks of the other also run the other way?</span></div></footer>';
    container.innerHTML = html;

    function card(cls, kind, title, text) {
      return '<article class="res-card ' + cls + '"><div class="res-ico">' + ICONS[cls] + '</div><span class="res-kind">' + esc(kind) + '</span><h4>' + esc(title) + '</h4><p>' + esc(text) + '</p></article>';
    }

    /* ---------- ratings ---------- */
    function renderRatings() {
      var list = container.querySelector('#res-list');
      list.innerHTML = rows.map(function (r) {
        var m = r.m, p = r.p, open = state.open === m.key, top = maxLevel(p);
        var score = p.missing ? 'Not scored' : p.nf ? 'No level' : p.levels.join(' and ') + ' / 5';
        var ladder = m.levels.map(function (lv, i) {
          var n = i + 1, here = p.levels.indexOf(n) !== -1;
          var cls = here ? 'here' : (top && n === top + 1) ? 'nextup' : (top && n < top) ? 'past' : (p.nf && n === 1) ? 'nextup' : '';
          var tag = here ? '<em>You are here</em>' : cls === 'nextup' ? '<em>Next step</em>' : '';
          return '<div class="res-lvl ' + cls + '"><b>Level ' + n + '</b><span>' + esc(lv.name) + '</span>' + tag + '</div>';
        }).join('');
        var did, go;
        if (p.missing) {
          did = 'We couldn’t score this one.'; go = 'Your response was still saved.';
        } else if (p.nf) {
          did = 'You described what happens, but not why. When an answer gives no explanation of the cause, this measure isn’t scored: “no explanation offered” is not a level.';
          go = 'To get a rating, say why you think it happens. Level 1 starts with any explanation of cause.' + exampleLine(m.levels[0]);
        } else {
          var d = detail[m.key], q = d ? (Array.isArray(d) ? d.map(function (e) { return e && e.quote; }).filter(Boolean)[0] : d.quote) : '';
          did = p.levels.map(function (n) { return 'Level ' + n + ', ' + m.levels[n - 1].name + ': ' + m.levels[n - 1].desc; }).join(' ') +
            (q ? ' You wrote: “' + q + '”' : '');
          go = top >= 5 ? 'This is the top of the scale.' : 'To reach level ' + (top + 1) + ', ' + m.levels[top].name + ': ' + m.levels[top].desc + exampleLine(m.levels[top]);
        }
        return '<div class="res-item' + (open ? ' open' : '') + '"><button type="button" class="res-rhead" data-key="' + m.key + '" aria-expanded="' + open + '" aria-controls="rb-' + m.key + '">' +
          '<span class="res-rname">' + esc(m.title) + '<small>' + esc(m.sub) + '</small></span><span class="res-blocks" aria-hidden="true">' + blocks(top) + '</span>' +
          '<span class="res-score">' + esc(score) + '</span><span class="res-chev">' + CHEV + '</span></button>' +
          '<div class="res-rbody" id="rb-' + m.key + '"><div class="res-cols"><div class="res-col"><span class="res-lbl">What your answer shows</span><p>' + esc(did) + '</p></div>' +
          '<div class="res-col go"><span class="res-lbl">Your next step</span><p>' + esc(go) + '</p></div></div><div class="res-ladder">' + ladder + '</div></div></div>';
      }).join('');
    }
    function exampleLine(lv) { return ctx.showExamples && lv.ex ? ' What that can sound like: “' + lv.ex + '”' : ''; }

    /* ---------- story ---------- */
    function renderStory() {
      var storyEl = container.querySelector('#res-story');
      if (!storyEl) return;
      var counts = { move: [0, 0], her: [0, 0], context: [0, 0] }, sel = null;
      clues.forEach(function (c, i) { counts[c.group][1]++; if (got[i]) counts[c.group][0]++; });
      var placed = (ctx.paragraphs || []).map(function (para) {
        var owner = new Array(para.length);
        clues.map(function (c, i) { return { c: c, i: i }; })
          .filter(function (x) { return para.indexOf(x.c.quote) !== -1; })
          .sort(function (a, b) { return b.c.quote.length - a.c.quote.length; })        // shorter clues win overlaps
          .forEach(function (x) { var at = para.indexOf(x.c.quote); for (var k = at; k < at + x.c.quote.length; k++) owner[k] = x.i; });
        var out = '', k = 0;
        while (k < para.length) {
          var o = owner[k], j = k;
          while (j < para.length && owner[j] === o) j++;
          var seg = para.slice(k, j);
          if (o === undefined) out += esc(seg);
          else {
            var c = clues[o], picked = state.clue === o; if (picked) sel = o;
            out += '<span role="button" tabindex="0" class="res-clue' + (got[o] ? ' got' : '') + '" data-i="' + o + '" aria-pressed="' + picked + '" style="background:' + GROUPS[c.group].bg + '">' + esc(seg) + '</span>';
          }
          k = j;
        }
        return '<p>' + out + '</p>';
      });
      storyEl.innerHTML = placed.join('');
      container.querySelector('#res-legend').innerHTML = ['move', 'her', 'context'].map(function (g) {
        return '<span><i style="background:' + GROUPS[g].dot + '"></i>' + esc(GROUPS[g].label) + ' <b>' + counts[g][0] + ' / ' + counts[g][1] + '</b></span>';
      }).join('');
      var side = container.querySelector('#res-side');
      if (sel !== null) {
        var c2 = clues[sel];
        side.innerHTML = '<span class="res-lbl"><i style="background:' + GROUPS[c2.group].dot + '"></i>' + esc(GROUPS[c2.group].label) + '</span>' +
          '<p class="res-phrase">“' + esc(c2.quote) + '”</p><p>' + esc(c2.tip) + '</p>' +
          '<span class="res-you ' + (got[sel] ? 'yes">You highlighted this one.' : 'no">You didn’t highlight this one.') + '</span>';
      } else {
        side.innerHTML = '<span class="res-lbl">Why it’s a clue</span><p>Select a coloured phrase in the story. You’ll see what FIA reads in it, and whether your highlights covered it.</p>' +
          '<p class="res-muted">Your highlights cover <b>' + found + '</b> of the ' + clues.length + ' clues.</p>';
      }
    }

    container.querySelector('#res-list').addEventListener('click', function (e) {
      var b = e.target.closest('.res-rhead'); if (!b) return;
      state.open = state.open === b.dataset.key ? null : b.dataset.key;
      renderRatings();
      var nb = container.querySelector('.res-rhead[data-key="' + b.dataset.key + '"]'); if (nb) nb.focus();
    });
    var storyEl = container.querySelector('#res-story');
    if (storyEl) {
      var pick = function (e) {
        var b = e.target.closest('.res-clue'); if (!b) return;
        if (e.type === 'keydown') { if (e.key !== 'Enter' && e.key !== ' ') return; e.preventDefault(); }
        var i = Number(b.dataset.i);
        state.clue = state.clue === i ? null : i;
        renderStory();
        var nb = container.querySelector('.res-clue[data-i="' + i + '"]'); if (nb) nb.focus();
      };
      storyEl.addEventListener('click', pick);
      storyEl.addEventListener('keydown', pick);
    }
    renderRatings();
    renderStory();
  }

  window.FIAResults = { render: render, _parseValue: parseValue, _coverage: coverage, _norm: norm };
})();
