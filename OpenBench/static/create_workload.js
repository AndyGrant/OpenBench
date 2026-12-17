
var config   = JSON.parse(document.getElementById('json-config'  ).textContent);
var engines  = JSON.parse(document.getElementById('json-engines' ).textContent);
var networks = JSON.parse(document.getElementById('json-networks').textContent);
var repos    = JSON.parse(document.getElementById('json-repos'   ).textContent);

var workload_type = null; // TEST, TUNE, or DATAGEN. Set by change_engine()

// # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
//                          ENGINES, AND FORM OPTIONS                         //
// # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

function get_dev_engine() {
    const selection = document.getElementById('dev_engine');
    return selection.options[selection.selectedIndex].value;
}

function get_base_engine() {
    const selection = document.getElementById('base_engine');
    return selection.options[selection.selectedIndex].value;
}

function create_network_options(field_id, engine) {

    var has_default     = false;
    var network_options = document.getElementById(field_id);

    // Delete all existing Networks
    while (network_options.length)
        network_options.remove(0);

    // Add each Network that matches the given engine
    for (const network of networks) {

        if (network.engine !== engine)
            continue;

        var opt      = document.createElement('option');
        opt.text     = network.name;
        opt.value    = network.sha256;
        opt.selected = network.default;
        network_options.add(opt)

        has_default = has_default || network.default;
    }

    { // Add a None option and set it to default if there was not one yet
        var opt       = document.createElement('option');
        opt.text      = 'None';
        opt.value     = '';
        opt.selected  = !has_default;
        network_options.add(opt);
    }
}

function set_engine(engine, target) {

    document.getElementById(target + '_engine').value = engine;
    document.getElementById(target + '_repo'  ).value = repos[engine] || engines[engine].source

    create_network_options(target + '_network', engine);
}

function change_engine(engine, target, type) {

    workload_type = type;
    set_engine(engine, target);

    // The presets belong to the Dev Engine. Any edit in progress is abandoned
    if (target == 'dev') {
        preset_edit = null;
        render_presets();
    }

    if (target == 'dev' && (type == 'TEST' || type == 'DATAGEN'))
        set_engine(engine, 'base');

    set_option('scale_nps', engines[engine].nps);
    set_option('scale_method', type == 'TUNE' ? 'DEV' : 'BASE');
}

function set_option(option_name, option_value) {

    const element = document.getElementById(option_name);

    if (element == null)
        console.log(option_name + ' was not found.');

    else if (element.tagName.toLowerCase() != 'select') {

        element.value = option_value;

        if (option_name == 'test_max_games') {
            document.getElementById('test_mode').value = "GAMES";
            document.getElementById('test_bounds').value = 'N/A';
            document.getElementById('test_confidence').value = 'N/A';
        }

        if (option_name == 'test_bounds' || option_name == 'test_confidence') {
            document.getElementById('test_mode').value = "SPRT";
            document.getElementById('test_max_games').value = 'N/A';
        }
    }

    else {
        for (let i = 0; i < element.options.length; i++)
            if (element.options[i].text === option_value || element.options[i].value === option_value)
                element.value = element.options[i].value;
    }
}

function set_test_type() {

    // When swapping from SPRT -> FIXED, we disable test_bounds and test_confidence
    // When swapping from FIXED -> SPRT, we disable test_max_games
    //
    // SPRT fields return to the defaults written in the html. Fixed Games has none

    var selectA  = document.getElementById('test_mode');
    var mode     = selectA.options[selectA.selectedIndex].value;

    var bounds     = document.getElementById('test_bounds');
    var confidence = document.getElementById('test_confidence');
    var max_games  = document.getElementById('test_max_games');

    if (mode == 'SPRT') {
        bounds.value     = bounds.defaultValue;
        confidence.value = confidence.defaultValue;
        max_games.value  = 'N/A';
    }

    if (mode == 'GAMES') {
        bounds.value     = 'N/A';
        confidence.value = 'N/A';
        max_games.value  = 40000;
    }
}

// # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
//                                  PRESETS                                   //
// # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

// A preset is a named set of form values, kept per Engine, for each type of
// workload. They are either global, or owned by the User, who alone sees them.
//
// Which values are saved is decided by the Server, which drops anything that is
// not a valid preset key. Repository links, for example, are never kept.

var preset_scope = 'user'; // 'user' or 'global'. What Save and Edit work on
var preset_edit  = null;   // While editing: { scope, order : [names], deleted : [names] }

// ---- Reading presets ---------------------------------------------------------

function get_presets(engine = get_dev_engine()) {
    return engines[engine][workload_type.toLowerCase() + '_presets'] || {};
}

function set_presets(presets) {
    engines[get_dev_engine()][workload_type.toLowerCase() + '_presets'] = presets;
}

function is_users_preset(preset) {
    return preset.owner != null;
}

function preset_names(scope) {

    // In button order. Presets that were never ordered, have no index, and go last
    const presets = get_presets();
    const index   = (name) => presets[name].index ?? Infinity;

    return Object.keys(presets)
        .filter((name) => is_users_preset(presets[name]) == (scope == 'user'))
        .sort((a, b) => (index(a) - index(b)) || a.localeCompare(b));
}

function all_preset_names() {
    return preset_names('global').concat(preset_names('user')); // The order of the buttons
}

// ---- Applying presets --------------------------------------------------------

function apply_first_preset() {

    // Run when the page opens, so that the form starts off filled in
    const names = all_preset_names();

    if (names.length)
        apply_preset(names[0]);

    // What the form opens with is the baseline that init_collapsible_sections()
    // compares against, so the preset's own values do not open a section
    for (const input of document.querySelectorAll('#content .form [data-default]'))
        input.dataset.default = input.value;
}

// Index and owner only organize the buttons. The Dev Branch is specific to the
// work at hand, so a preset must never overwrite what the User has typed in
const PRESET_NEVER_APPLIED = ['index', 'owner', 'dev_branch'];

function apply_preset(name) {

    const settings = get_presets()[name];

    for (const option in settings)
        if (!PRESET_NEVER_APPLIED.includes(option))
            set_option(option, settings[option]);

    // For cross-engine tests, keep the original Hash/Threads, but
    // add any other settings that might be specific to the engine
    if (workload_type == 'TEST' || workload_type == 'DATAGEN')
        retain_specific_options(get_presets(get_base_engine())[name] || {});
}

function retain_specific_options(settings) {

    // This is not applicable for self-play
    if (get_dev_engine() == get_base_engine() || settings.base_options === undefined)
        return;

    // Take the Base Engine's own options, but with the Threads and Hash of the Dev Options
    const dev_options = document.getElementById('dev_options').value;
    let base_options  = settings.base_options;

    for (const option of ['Threads', 'Hash']) {

        const value = dev_options.match(new RegExp('\\b' + option + '\\s*=\\s*(\\d+)\\b'));

        if (value)
            base_options = base_options.replace(new RegExp('\\b' + option + '\\s*=\\s*\\d+\\b', 'g'), option + '=' + value[1]);
    }

    set_option('base_options', base_options);

    // Retain the base engine's original base_branch, instead of letting the dev engine override
    if (settings.base_branch !== undefined)
        set_option('base_branch', settings.base_branch);
}

// ---- Talking to the Server ---------------------------------------------------

async function post_presets(action, body) {

    const url = '/api/presets/' + encodeURIComponent(get_dev_engine()) + '/'
              + workload_type.toLowerCase() + '/' + action;

    const response = await fetch(url, {
        method      : 'POST',
        credentials : 'same-origin',
        headers     : {
            'Content-Type' : 'application/json',
            'X-CSRFToken'  : document.querySelector('[name=csrfmiddlewaretoken]').value,
        },
        body : JSON.stringify(body),
    });

    // Successful replies are the presets as the Server now holds them, in order
    let data = {};
    try { data = await response.json(); } catch (e) {}
    return { ok : response.ok, status : response.status, data : data };
}

function collect_current_settings() {

    // Every field on the form that has an id. Fields holding N/A do not apply to
    // the current mode, such as the bounds of an SPRT while playing Fixed Games
    let settings = {};

    for (const element of document.querySelectorAll('#content form input[id], #content form select[id], #content form textarea[id]'))
        if (element.value != 'N/A' && element.id != 'dev_branch')
            settings[element.id] = element.value;

    return settings;
}

async function save_preset(scope, name, overwrite) {

    if (name === undefined) {
        name = window.prompt('Name for the new ' + (scope == 'global' ? 'global ' : '') + 'preset:');
        if (name === null)
            return;
    }

    const reply = await post_presets('', {
        scope     : scope,
        name      : name,
        settings  : collect_current_settings(),
        overwrite : !!overwrite,
    });

    if (reply.status == 409 && reply.data.error == 'exists') {
        if (window.confirm('A preset named "' + name + '" already exists. Replace it?'))
            save_preset(scope, name, true);
        return;
    }

    if (!reply.ok)
        return window.alert(reply.data.error == 'taken'
            ? 'The name "' + name + '" belongs to a preset that you are not able to replace.'
            : reply.data.error || 'Unable to save the preset.');

    set_presets(reply.data);
    render_presets();
}

async function finish_preset_edit() {

    const reply = await post_presets('order/', {
        scope  : preset_edit.scope,
        order  : preset_edit.order,
        delete : preset_edit.deleted,
    });

    if (!reply.ok)
        return window.alert(reply.data.error || 'Unable to save the changes.');

    set_presets(reply.data);
    preset_edit = null;
    render_presets();
}

// ---- Rendering the buttons ---------------------------------------------------

function make_button(text, onclick, ...classes) {

    // A button without an onclick is greyed out, and does nothing
    var btn       = document.createElement('button');
    btn.type      = 'button';
    btn.innerText = text;
    btn.onclick   = onclick;
    btn.disabled  = (onclick == null);
    btn.classList.add('anchorbutton', 'mt-1', ...classes);
    return btn;
}

function add_grid_button(grid, text, onclick, style) {

    // Four to a row. The button goes in a div, so that we can handle padding
    const column = grid.children.length % 4;

    var div = document.createElement('div');
    div.classList.add('col-half');

    if (column != 0) div.classList.add('pl-half');
    if (column != 3) div.classList.add('pr-half');

    div.appendChild(make_button(text, onclick, style, 'w-100'));
    grid.append(div);
    return div;
}

function render_presets() {

    const grid       = document.getElementById('test-mode-buttons');
    const can_global = !!engines[get_dev_engine()].can_edit_global;
    const presets    = get_presets();

    // Without permission for the global presets, we can only work on our own
    if (!can_global)
        preset_scope = 'user';

    // Global presets first. The ones being edited are shown in the edit's order
    const names = { global : preset_names('global'), user : preset_names('user') };

    if (preset_edit)
        names[preset_edit.scope] = preset_edit.order;

    grid.replaceChildren();

    for (const name of names.global.concat(names.user)) {

        const mine = is_users_preset(presets[name]);
        const div  = add_grid_button(grid, name,
            preset_edit ? null : () => apply_preset(name), mine ? 'btn-preset-user' : 'btn-preset');

        // Only the kind of preset being edited can be dragged around, or deleted
        if (preset_edit && mine == (preset_edit.scope == 'user'))
            make_preset_editable(div, name);
        else if (preset_edit)
            div.classList.add('out-of-scope');
    }

    // The next button saves the current setup, and greyed out ones complete the row
    add_grid_button(grid, preset_scope == 'global' ? 'Save Global' : 'Save Personal',
        preset_edit ? null : () => save_preset(preset_scope), 'btn-start');

    while (grid.children.length % 4 != 0)
        add_grid_button(grid, '\u00a0', null, 'btn-empty');

    render_preset_controls(can_global);
}

function render_preset_controls(can_global) {

    // Under the grid: a toggle for Personal/Global, then Edit, or Cancel and Done
    const controls = document.getElementById('preset-edit-controls');
    const is_global = (preset_scope == 'global');

    function add(text, onclick, ...classes) {
        controls.append(make_button(text, onclick, 'btn-edit', ...classes));
    }

    controls.replaceChildren();

    add(is_global ? 'Global' : 'Personal', (preset_edit || !can_global) ? null : () => {
        preset_scope = is_global ? 'user' : 'global';
        render_presets();
    }, is_global ? 'btn-preset' : 'btn-preset-user');

    if (preset_edit) {
        add('Cancel', () => { preset_edit = null; render_presets(); });
        add('Done', finish_preset_edit);
    }

    else {
        const order = preset_names(preset_scope);
        add('Edit', order.length == 0 ? null : () => {
            preset_edit = { scope : preset_scope, order : order, deleted : [] };
            render_presets();
        });
    }
}

function make_preset_editable(div, name) {

    // Dropping a button onto another puts it in that position
    div.classList.add('preset-slot');
    div.draggable = true;

    div.ondragstart = (event) => event.dataTransfer.setData('text/plain', name);
    div.ondragover  = (event) => event.preventDefault();

    div.ondrop = (event) => {
        event.preventDefault();

        const order   = preset_edit.order;
        const dragged = event.dataTransfer.getData('text/plain');

        if (dragged != name && order.includes(dragged)) {
            order.splice(order.indexOf(dragged), 1);
            order.splice(order.indexOf(name), 0, dragged);
            render_presets();
        }
    };

    // Deleted presets leave the order now, and are removed by the Server on Done
    const del     = document.createElement('button');
    del.type      = 'button';
    del.innerText = '\u00d7';
    del.title     = 'Delete ' + name;
    del.classList.add('preset-delete');

    del.onclick = () => {
        preset_edit.order.splice(preset_edit.order.indexOf(name), 1);
        preset_edit.deleted.push(name);
        render_presets();
    };

    div.appendChild(del);
}

function init_regex_selector(field_id, options_id, names_id) {

    // Show every possible value as a chip, grey until the user types a regex.
    // Then each chip turns green if the regex matches it, or red if not. An
    // empty or invalid regex leaves everything grey.

    var field   = document.getElementById(field_id);
    var holder  = document.getElementById(options_id);
    var names   = JSON.parse(document.getElementById(names_id).textContent);
    var chips   = [];

    for (const name of names) {
        var chip = document.createElement('span');
        chip.className   = 'regex-option';
        chip.textContent = name;
        holder.appendChild(chip);
        chips.push(chip);
    }

    function update() {

        var regex = null;

        try { regex = field.value ? new RegExp(field.value) : null; }
        catch (e) { regex = null; }

        for (const chip of chips)
            chip.className = 'regex-option' + (regex ? (regex.test(chip.textContent) ? ' match' : ' miss') : '');
    }

    field.addEventListener('input', update);
    update(); // The field may already hold a default

    // Browsers restore typed values when navigating back, which can happen
    // after the initial load, so refresh the chips once that has settled
    window.addEventListener('pageshow', update);
}

function init_collapsible_sections() {

    // Headings marked "collapsible" in the template toggle the rows that follow
    // them, up to the next heading. Those also marked "collapsed" start hidden.
    // Hidden inputs are still submitted with the form. A collapsed section is
    // opened if one of its inputs, marked with a data-default, no longer holds
    // that default, e.g. a value the browser restored after navigating back.
    // The defaults are updated by apply_first_preset() to what the form opens with.

    function apply(heading) {
        var hide = heading.classList.contains('collapsed');
        for (var el = heading.nextElementSibling; el && el.tagName !== 'H3'; el = el.nextElementSibling)
            el.style.display = hide ? 'none' : '';
    }

    function has_changed_input(heading) {
        for (var el = heading.nextElementSibling; el && el.tagName !== 'H3'; el = el.nextElementSibling)
            for (const input of el.querySelectorAll('[data-default]'))
                if (input.value !== input.dataset.default)
                    return true;
        return false;
    }

    for (const heading of document.querySelectorAll('#content .form h3.collapsible')) {

        heading.addEventListener('click', function () {
            heading.classList.toggle('collapsed');
            apply(heading);
        });

        window.addEventListener('pageshow', function () {
            if (has_changed_input(heading)) {
                heading.classList.remove('collapsed');
                apply(heading);
            }
        });

        apply(heading);
    }
}
