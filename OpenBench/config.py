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
import os

from OpenSite.settings import PROJECT_PATH

OPENBENCH_STATIC_VERSION = 'v30'

OPENBENCH_CONFIG = None # Initialized by OpenBench/apps.py

def create_openbench_config():

    with open(os.path.join(PROJECT_PATH, 'Config', 'config.json')) as fin:
        config_dict = json.load(fin)
        verify_general_config(config_dict)

    return config_dict

def verify_general_config(conf):

    assert type(conf.get('client_version'  ) == int)
    assert type(conf.get('client_repo_url' ) == str)
    assert type(conf.get('client_repo_ref' ) == str)

    assert type(conf.get('fastchess_min_version') == str)
    assert type(conf.get('fastchess_repo_url') == str)
    assert type(conf.get('fastchess_repo_ref') == str)

    assert type(conf.get('use_cross_approval'         ) == bool)
    assert type(conf.get('require_login_to_view'      ) == bool)
    assert type(conf.get('require_manual_registration') == bool)
    assert type(conf.get('balance_engine_throughputs' ) == bool)

    # Serving of Networks and PGNs may be handed off to an nginx reverse proxy.
    # The root must match an "internal" nginx location, aliased to Media/. ie:
    #     location /x-accel-media/ { internal; alias /path/to/OpenBench/Media/; }

    assert type(conf.get('use_x_accel_redirect' )) == bool
    assert type(conf.get('x_accel_redirect_root')) == str
    assert conf['x_accel_redirect_root'].startswith('/')
