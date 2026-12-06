# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                                                                             #
#   OpenBench is a chess engine testing framework authored by Andrew Grant.   #
#   <https://github.com/AndyGrant/OpenBench>           <andrew@grantnet.us>   #
#                                                                             #
#   OpenBench is free software: you can redistribute it and/or modify         #
#   it under the terms of the GNU General Public License as published by      #
#   the Free Software Foundation, either version 3 of the License, or         #
#   (at your option) any later version.                                       #
#                                                                             #
#   OpenBench is distributed in the hope that it will be useful,              #
#   but WITHOUT ANY WARRANTY; without even the implied warranty of            #
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the             #
#   GNU General Public License for more details.                              #
#                                                                             #
#   You should have received a copy of the GNU General Public License         #
#   along with this program.  If not, see <http://www.gnu.org/licenses/>.     #
#                                                                             #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

import json
import re

from django.db import transaction

from OpenBench.models import EngineConfig

# Engine presets are saved from the workload creation page, and applied by
# create_workload.js. Each EngineConfig holds one group of presets per type,
# each group mapping a preset name to its settings.

PRESET_TYPES = [ 'test_presets', 'tune_presets', 'datagen_presets' ]

# Keys shared by every type of preset. Values are the widget ids in create_workload.html

COMMON_PRESET_KEYS = [

    # Set by the server, and never applied to the page. The index is the position
    # of the preset's button, among those with the same owner. The owner is the id
    # of the User who saved it, and is absent for the global presets of an Engine.
    'index',
    'owner',


    'dev_branch',
    'dev_options',
    'dev_time_control',

    'book_name',
    'upload_pgns',
    'priority',
    'throughput',
    'syzygy_wdl',

    'syzygy_adj',
    'win_adj',
    'draw_adj',

    'isa_regex',
    'uarch_regex',
    'scale_method',
]

BASE_PRESET_KEYS = [
    'base_branch',
    'base_options',
    'base_time_control',
    'workload_size',
]

PRESET_KEYS = {

    'test_presets' : COMMON_PRESET_KEYS + BASE_PRESET_KEYS + [
        'test_bounds',
        'test_confidence',
        'test_max_games',
    ],

    'tune_presets' : COMMON_PRESET_KEYS + [
        'spsa_reporting_type',
        'spsa_distribution_type',
        'spsa_alpha',
        'spsa_gamma',
        'spsa_A_ratio',
        'spsa_iterations',
        'spsa_pairs_per',
    ],

    'datagen_presets' : COMMON_PRESET_KEYS + BASE_PRESET_KEYS + [
        'datagen_custom_genfens',
        'datagen_play_reverses',
        'datagen_max_games',
    ],
}

def verify_engine_presets(presets):

    # Schema for an EngineConfig.presets JSONField. Returns an error message,
    # or None. Every preset type is required, and each preset may only
    # contain the keys its type knows how to apply.

    if type(presets) != dict:
        return 'Presets must be a json object'

    if sorted(presets.keys()) != sorted(PRESET_TYPES):
        return 'Presets must contain exactly: %s' % (', '.join(PRESET_TYPES))

    for preset_type, group in presets.items():

        if type(group) != dict:
            return '%s must be a json object' % (preset_type)

        for name, preset in group.items():

            if type(preset) != dict:
                return '%s "%s" must be a json object' % (preset_type, name)

            for key in preset.keys():
                if key not in PRESET_KEYS[preset_type]:
                    return '%s "%s" contains invalid key: %s' % (preset_type, name, key)

    return None

# Helpers for the api/presets endpoints. A group is {name : settings}. Presets
# are either global, or owned by a User, who is the only one that may see them.
# Each carries an "index", since json objects do not promise an order.

def ordered_names(group):

    # Global presets first, then the owned ones. Never-ordered presets go last
    def key(name):
        return (group[name].get('owner') is not None, group[name].get('index', float('inf')), name)

    return sorted(group.keys(), key=key)

def ordered_group(group):
    return { name : group[name] for name in ordered_names(group) }

def visible_group(group, user_id):
    return ordered_group({
        name : preset for name, preset in group.items()
        if preset.get('owner') is None or preset.get('owner') == user_id
    })

def visible_presets(presets, user_id):
    return { x : visible_group((presets or {}).get(x, {}), user_id) for x in PRESET_TYPES }

def add_preset(group, name, settings, overwrite, owner):

    # Returns None on success, 'exists' if the name is taken by a preset of
    # ours that we may not replace without asking, and 'taken' if it is not ours

    existing = group.get(name)

    if existing and existing.get('owner') != owner:
        return 'taken'

    if existing and not overwrite:
        return 'exists'

    # Replacing keeps the button where it was. New presets go on to the end
    if existing:
        index = existing.get('index', len(group))
    else:
        mine  = [ x.get('index', -1) for x in group.values() if x.get('owner') == owner ]
        index = max(mine + [ -1 ]) + 1

    settings = { k : v for k, v in settings.items() if k not in ('index', 'owner') }
    group[name] = { **settings, 'index' : index, **({} if owner is None else { 'owner' : owner }) }

def reorder_presets(group, order, delete, owner):

    # Only touches the presets of the given owner. Names in neither list, such as
    # those saved while this was being edited, are kept, after the listed ones.

    mine     = [ x for x in ordered_names(group) if group[x].get('owner') == owner ]
    delete   = [ x for x in delete if x in mine ]
    unlisted = [ x for x in mine if x not in order and x not in delete ]
    final    = [ x for x in order if x in mine and x not in delete ] + unlisted

    for index, name in enumerate(final):
        group[name]['index'] = index

    for name in delete:
        del group[name]


# The api/presets endpoints. Presets are either global, or owned by a User, who is
# the only one to see them. Anyone enabled may change their own. Global ones need
# Manager, or Engine owner, permissions. All replies carry the presets visible to
# the requester, in order. Failures are raised as a PresetError.

class PresetError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status  = status

def can_edit_global(config, user, is_manager):
    return is_manager or (user.is_authenticated and config.owner_id == user.id)

def full_type(url_type):

    # Presets are stored as test_presets and so on, but the URLs say test
    if url_type is not None and url_type + '_presets' not in PRESET_TYPES:
        raise PresetError('Unknown preset type', 404)

    return None if url_type is None else url_type + '_presets'

def read_presets(engine, url_type, user_id):

    if not (config := EngineConfig.objects.filter(name=engine).first()):
        raise PresetError('Engine not found. Check /api/config/ for a full list', 404)

    presets = visible_presets(config.presets, user_id)
    preset_type = full_type(url_type)

    return presets if preset_type is None else presets[preset_type]

def parse_save(body, preset_type):

    # Returns the name and settings of the preset, and whether it may replace another
    name      = body['name'].strip()
    settings  = body['settings']
    overwrite = bool(body.get('overwrite', False))

    if not re.match(r'^[a-zA-Z0-9_.+ -]{1,24}$', name):
        raise PresetError('Names must be 1-24 characters of letters, digits, spaces, or _.+-')

    if type(settings) != dict:
        raise PresetError('Malformed settings')

    # Settings that cannot be applied by a preset, like repository links, are dropped
    settings = { k : v for k, v in settings.items() if k in PRESET_KEYS[preset_type] }
    settings = { k : v for k, v in settings.items() if k not in ('index', 'owner') }

    if not all(type(v) == str and len(v) <= 1024 for v in settings.values()):
        raise PresetError('Malformed settings')

    return name, settings, overwrite

def parse_order(body):

    # Returns the names in their new order, and the names to be deleted
    order  = body['order']
    delete = body.get('delete', [])

    if not all(type(x) == str for x in order + delete):
        raise PresetError('Malformed request')

    return order, delete

def write_presets(engine, url_type, action, raw_body, user, is_manager):

    # Saves a preset when there is no action, and reorders or deletes them for "order"
    if url_type is None:
        raise PresetError('Unsupported request', 405)

    if action not in [ None, 'order' ]:
        raise PresetError('Unknown action', 404)

    preset_type = full_type(url_type)

    try:
        body  = json.loads(raw_body)
        scope = body['scope']
        assert scope in [ 'user', 'global' ]
        change = parse_save(body, preset_type) if action is None else parse_order(body)
    except PresetError:
        raise
    except Exception:
        raise PresetError('Malformed request')

    with transaction.atomic():

        if not (config := EngineConfig.objects.select_for_update().filter(name=engine).first()):
            raise PresetError('No such Engine exists', 404)

        if scope == 'global' and not can_edit_global(config, user, is_manager):
            raise PresetError('You may not change the global presets of this Engine', 403)

        owner   = None if scope == 'global' else user.id
        presets = config.presets or {}
        group   = presets.setdefault(preset_type, {})

        if action is None:
            if (problem := add_preset(group, *change, owner)):
                raise PresetError(problem, 409)
        else:
            reorder_presets(group, *change, owner)

        config.presets = presets
        config.save()

    return visible_group(group, user.id)
