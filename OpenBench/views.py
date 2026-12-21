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

import csv, io, os, re, json, secrets

import django.http
import django.shortcuts
import django.contrib.auth

import OpenBench.config
import OpenBench.model_utils
import OpenBench.presets
import OpenBench.spsa_utils
import OpenBench.utils

from OpenBench.workloads.create_workload import create_workload
from OpenBench.workloads.get_workload import get_workload
from OpenBench.workloads.modify_workload import modify_workload
from OpenBench.workloads.verify_workload import verify_workload
from OpenBench.workloads.view_workload import view_workload, fetch_results, fetch_result_summaries

from OpenBench.config import OPENBENCH_CONFIG, OPENBENCH_STATIC_VERSION
from OpenSite.settings import PROJECT_PATH

from OpenBench.models import *
from django.contrib.auth.models import User
from OpenSite.settings import MEDIA_ROOT

from django.db import transaction
from django.db.models import F, Q
from django.http import HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.core.files.storage import FileSystemStorage
from django.core.files.base import ContentFile
from django.utils import timezone

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                              GENERAL UTILITIES                              #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

ERROR_MESSAGES = {
    'disabled'            : 'Account has not been enabled. Contact an Administrator',
    'fakeuser'            : 'This is not a real OpenBench User. Create an OpenBench account',
    'requires_login'      : 'All pages require a user login to access',
    'manual_registration' : 'Registration can only be done via an Administrator',
}

class UnableToAuthenticate(Exception):
    pass

def render(request, template, content={}, always_allow=False, error=None, warning=None, status=None):

    data = content.copy()
    data.update({ 'config' : OPENBENCH_CONFIG })
    data.update({ 'static_version' : OPENBENCH_STATIC_VERSION })

    # Every page lists the Engines in the sidebar. Lazy, so pages that do not
    # reference it in their Template never execute the query.
    data.setdefault('engines', EngineConfig.objects.filter(enabled=True).order_by('name'))

    if OPENBENCH_CONFIG['require_login_to_view']:
        if not request.user.is_authenticated and not always_allow:
            return redirect(request, '/login/',  error=ERROR_MESSAGES['requires_login'])

    if request.user.is_authenticated:

        profile = Profile.objects.filter(user=request.user)
        data.update({'profile' : profile.first()})

        if profile.first() and not profile.first().enabled:
            request.session['error_message'] = ERROR_MESSAGES['disabled']

        elif request.user.is_authenticated and not profile.first():
            request.session['error_message'] = ERROR_MESSAGES['fakeuser']

    if error:
        request.session['error_message'] = error

    if warning:
        request.session['warning_message'] = error

    if status:
        request.session['status_message'] = status

    response = django.shortcuts.render(request, 'OpenBench/{0}'.format(template), data)

    for key in ['status_message', 'warning_message', 'error_message']:
        if key in request.session: del request.session[key]

    return response

def redirect(request, destination, error=None, warning=None, status=None):

    if error:
        request.session['error_message'] = error

    if warning:
        request.session['warning_message'] = warning

    if status:
        request.session['status_message'] = status

    return django.http.HttpResponseRedirect(destination)

def authenticate(request, requireEnabled=False):

    try:
        user = django.contrib.auth.authenticate(
            username = request.POST['username'],
            password = request.POST['password'])

        if requireEnabled:
            profile = OpenBench.models.Profile.objects.get(user=user)
            if not profile.enabled: raise UnableToAuthenticate()

    except Exception:
        raise UnableToAuthenticate()

    if user is None:
        raise UnableToAuthenticate()

    return user

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                            ADMINISTRATIVE VIEWS                             #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def register(request):

    if request.method == 'GET':
        if not OPENBENCH_CONFIG['require_manual_registration']:
            return render(request, 'register.html', always_allow=True)
        return redirect(request, '/login/', error=ERROR_MESSAGES['manual_registration'])

    if request.POST['password1'] != request.POST['password2']:
        return redirect(request, '/register/', error='Passwords do not match')

    if not request.POST['username'].isalnum():
        return redirect(request, '/register/', error='Alpha-numeric usernames Only')

    if User.objects.filter(username=request.POST['username']):
        return redirect(request, '/register/', error='That username is already taken')

    email    = request.POST['email']
    username = request.POST['username']
    password = request.POST['password1']

    user = User.objects.create_user(username, email, password)
    django.contrib.auth.login(request, user)
    Profile.objects.create(user=user)

    return redirect(request, '/index/')

def login(request):

    if request.method == 'GET':
        return render(request, 'login.html', always_allow=True)

    try:
        django.contrib.auth.login(request, authenticate(request))
        return redirect(request, '/index/')

    except UnableToAuthenticate:
        return redirect(request, '/login/', error='Unable to authenticate user')

def logout(request):

    django.contrib.auth.logout(request)
    return redirect(request, '/index/', status='Logged out')

def profile(request):

    if not request.user.is_authenticated:
        return redirect(request, '/login/')

    if not Profile.objects.filter(user=request.user).first():
        return redirect(request, '/index/')

    if request.method == 'GET':
        return render(request, 'profile.html')

    changes_message = ''
    if request.user.email != request.POST['email']:
        changes_message += 'Updated email address to %s' % (request.POST['email'])
        request.user.email = request.POST['email']
        request.user.save()

    if request.POST['password1'] != request.POST['password2']:
        return redirect(request, '/profile/', status=changes_message, error='Passwords do not match')

    if request.POST['password1']:
        request.user.set_password(request.POST['password1'])
        request.user.save()
        django.contrib.auth.login(request, request.user)
        changes_message += '\nUpdated password'

    return redirect(request, '/profile/', status=changes_message.removeprefix('\n'))

def profile_config(request):

    if not request.user.is_authenticated:
        return redirect(request, '/login/')

    if not (profile := Profile.objects.filter(user=request.user).first()):
        return redirect(request, 'index')

    if request.method == 'GET':
        return render(request, 'profile.html')

    changes = ''

    if (engine := request.POST.get('default-status', profile.engine)) != profile.engine:
        changes += 'Set %s as the default, replacing %s\n' % (engine, profile.engine)
        profile.engine = engine

    for engine in json.loads(request.POST.get('deleted-repos', '[]')):
        profile.repos.pop(engine, False)
        changes += 'Deleted Engine: %s\n' % (engine)

    for (engine, current_repo) in profile.repos.items():
        repo_name = request.POST.get('engine-repo-%s' % (engine), '').removesuffix('/')
        repo = 'https://github.com/%s' % (repo_name)

        if repo != current_repo and repo_name:
            changes += 'Updated Engine: %s to use %s\n' % (engine, repo)
            profile.repos[engine] = repo

    if changes:
        profile.save()

    engine_name = request.POST.get('new-engine-name', 'None')
    engine_repo = request.POST.get('new-engine-repo', '').removesuffix('/')

    if engine_name != 'None' and engine_repo:

        if not engine_repo.startswith('https://github.com/'):
            return redirect(request, '/profile/', error='Repositories must be on Github')

        if not profile.engine:
            profile.engine = engine_name

        changes += 'Added Engine: %s at %s' % (engine_name, engine_repo)
        profile.repos[engine_name] = engine_repo
        profile.save()

    return redirect(request, '/profile/', status=changes)

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                               TEST LIST VIEWS                               #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def index(request, page=1):

    pending   = OpenBench.utils.get_pending_tests()
    active    = OpenBench.utils.get_active_tests()
    completed = OpenBench.utils.get_completed_tests()

    start, end, paging = OpenBench.utils.getPaging(completed, int(page), 'index')

    data = {
        'pending'   : pending,
        'active'    : OpenBench.utils.group_active_tests_by_priority(active),
        'completed' : completed[start:end],
        'paging'    : paging,
        'status'    : OpenBench.utils.getMachineStatus(),
    }

    return render(request, 'index.html', data)

def user(request, username, page=1):

    pending   = OpenBench.utils.get_pending_tests().filter(author=username)
    active    = OpenBench.utils.get_active_tests().filter(author=username)
    completed = OpenBench.utils.get_completed_tests().filter(author=username)

    start, end, paging = OpenBench.utils.getPaging(completed, int(page), 'user/%s' % (username))

    data = {
        'pending'   : pending,
        'active'    : OpenBench.utils.group_active_tests_by_priority(active),
        'completed' : completed[start:end],
        'paging'    : paging,
        'status'    : OpenBench.utils.getMachineStatus(username),
    }

    return render(request, 'index.html', data)

def greens(request, page=1):

    completed = OpenBench.utils.get_completed_tests().filter(passed=True)
    start, end, paging = OpenBench.utils.getPaging(completed, int(page), 'greens')

    data = { 'completed' : completed[start:end], 'paging' : paging }
    return render(request, 'index.html', data)

def search(request):

    # Search uses GET so the parameters live in the URL and can be shared.
    # With no parameters at all, simply present the empty search form.

    # Disabled Books are still offered, so older Workloads remain searchable
    books = Book.objects.all().order_by('name')

    if not (params := request.GET):
        return render(request, 'search.html', { 'books' : books })

    tests  = Test.objects.all()

    # Optional field-based filters, defaulting to no restriction

    if params.get('dev-engine'):
        tests = tests.filter(dev_engine=params['dev-engine'])

    if params.get('base-engine'):
        tests = tests.filter(base_engine=params['base-engine'])

    if params.get('workload-type'):
        tests = tests.filter(test_mode=params['workload-type'])

    if params.get('opening-book'):
        tests = tests.filter(book_name=params['opening-book'])

    if params.get('info-contains'):
        tests = tests.filter(info__icontains=params['info-contains'])

    if params.get('dev-network'):
        tests = tests.filter(dev_netname__icontains=params['dev-network'])

    if params.get('base-network'):
        tests = tests.filter(base_netname__icontains=params['base-network'])

    # Authors are space-separated; match any of them case-insensitively

    if authors := params.get('authors', '').split():
        query = Q()
        for author in authors:
            query |= Q(author__iexact=author)
        tests = tests.filter(query)

    # Test statuses. These default to shown, except for deleted, so the URL
    # only carries the deviations: hide-<status>, or show-deleted to opt in.

    if 'hide-greens' in params:
        tests = tests.annotate(x=F('elolower') + F('eloupper')).exclude(x__gte=0, passed=True)

    if 'hide-yellows' in params:
        tests = tests.exclude(failed=True, wins__gte=F('losses'))

    if 'hide-reds' in params:
        tests = tests.exclude(failed=True, wins__lt=F('losses'))

    if 'hide-blues' in params:
        tests = tests.annotate(x=F('elolower') + F('eloupper')).exclude(x__lt=0, passed=True)

    if 'hide-stopped' in params:
        tests = tests.exclude(passed=False, failed=False)

    if 'show-deleted' not in params:
        tests = tests.exclude(deleted=True)

    # Keywords match the dev branch name, ANDed against the database so we never
    # pull non-matching rows into Python. Any single keyword is enough to match.

    if keywords := params.get('keywords', '').split():
        query = Q()
        for keyword in keywords:
            query |= Q(dev__name__icontains=keyword)
        tests = tests.filter(query)

    # A workload is single-threaded only when both engines run with "Threads=1"

    dev_single  = Q(dev_options__contains='Threads=1 ')  | Q(dev_options__endswith='Threads=1')
    base_single = Q(base_options__contains='Threads=1 ') | Q(base_options__endswith='Threads=1')

    if params.get('threads') == 'single':
        tests = tests.filter(dev_single & base_single)

    elif params.get('threads') == 'multi':
        tests = tests.exclude(dev_single & base_single)

    # The time control type is determined by the shape of the stored string, so
    # it can be matched with prefix / substring lookups rather than in Python.

    TC      = OpenBench.utils.TimeControl
    tc_type = params.get('tc-type', '')

    if tc_type == TC.FIXED_NODES:
        tests = tests.filter(dev_time_control__startswith='N=')
    elif tc_type == TC.FIXED_DEPTH:
        tests = tests.filter(dev_time_control__startswith='D=')
    elif tc_type == TC.FIXED_TIME:
        tests = tests.filter(dev_time_control__startswith='MT=')
    elif tc_type == TC.CYCLIC:
        tests = tests.filter(dev_time_control__contains='/')
    elif tc_type == TC.FISCHER:
        tests = tests.exclude(dev_time_control__contains='=') \
                     .exclude(dev_time_control__contains='/')

    # A specific time control value is matched as a loose substring of the dev
    # control string, leaving it to the user to phrase it how it is stored.

    if tc_value := params.get('tc-value-input', ''):
        tests = tests.filter(dev_time_control__contains=tc_value)

    filtered = list(tests)

    # Echo the submitted values back so the form stays populated for tweaking

    form = {
        'keywords'      : params.get('keywords', ''),
        'info'          : params.get('info-contains', ''),
        'authors'       : params.get('authors', ''),
        'dev_engine'    : params.get('dev-engine', ''),
        'base_engine'   : params.get('base-engine', ''),
        'dev_network'   : params.get('dev-network', ''),
        'base_network'  : params.get('base-network', ''),
        'workload_type' : params.get('workload-type', ''),
        'book'          : params.get('opening-book', ''),
        'tc_type'       : params.get('tc-type', ''),
        'tc_value'      : params.get('tc-value-input', ''),
        'threads'       : params.get('threads', ''),
        'hide_greens'   : 'hide-greens'  in params,
        'hide_yellows'  : 'hide-yellows' in params,
        'hide_reds'     : 'hide-reds'    in params,
        'hide_blues'    : 'hide-blues'   in params,
        'hide_stopped'  : 'hide-stopped' in params,
        'show_deleted'  : 'show-deleted' in params,
    }

    error = 'No matching tests found' if not len(filtered) else None
    data  = { 'tests' : reversed(filtered), 'form' : form, 'books' : books }
    return render(request, 'search.html', data, error=error)

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                           GENERAL DATA TABLE VIEWS                          #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def users(request):

    data = { 'profiles' : Profile.objects.order_by('-games', '-tests') }
    return render(request, 'users.html', data)

def event(request, pk):

    try:
        with open(os.path.join(MEDIA_ROOT, LogEvent.objects.get(id=pk).log_file)) as fin:
            return render(request, 'event.html', { 'content' : fin.read() })
    except:
        return redirect(request, '/index/', error='No logs for event exist')

def events_actions(request, page=1):

    events = LogEvent.objects.all().filter(machine_id=0).order_by('-id')
    start, end, paging = OpenBench.utils.getPaging(events, int(page), 'events')

    data = { 'events' : events[start:end], 'paging' : paging };
    return render(request, 'events.html', data)

def events_errors(request, page=1):

    events = LogEvent.objects.all().exclude(machine_id=0).order_by('-id')
    start, end, paging = OpenBench.utils.getPaging(events, int(page), 'errors')

    data = { 'events' : events[start:end], 'paging' : paging };
    return render(request, 'errors.html', data)

def machines(request, pk=None):

    if pk == None:
        data = { 'machines' : OpenBench.utils.getRecentMachines() }
        return render(request, 'machines.html', data)

    try:
        data = { 'machine' : OpenBench.models.Machine.objects.get(id=int(pk)) }
        return render(request, 'machine.html', data)

    except:
        return redirect(request, '/machines/', error='Machine does not exist')


# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                            TEST MANAGEMENT VIEWS                            #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def workload(request, workload_type, pk, action=None):

    if action != None:
        return modify_workload(request, pk, action)

    if not (workload := Test.objects.select_related('spsa_run').filter(id=int(pk)).first()):
        return redirect(request, '/index/', error='No such Workload exists')

    # Trying to view a Tune as a Test, for example
    if workload.workload_type_str() != workload_type:
        return django.http.HttpResponseRedirect('/%s/%d/' % (workload.workload_type_str(), int(pk)))

    return view_workload(request, workload, workload_type.upper())

def new_workload(request, workload_type):

    if workload_type.upper() not in [ 'TEST', 'TUNE', 'DATAGEN' ]:
        return redirect(request, '/index/', error='Unknown Workload type')

    return create_workload(request, workload_type.upper())

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                          NETWORK MANAGEMENT VIEWS                           #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def networks(request, engine=None, action=None, name=None, client=False):

    # Without an identifier and a valid action, all we can do is view the list
    if not name or action.upper() not in ['UPLOAD', 'DEFAULT', 'DELETE', 'DOWNLOAD', 'EDIT']:
        networks = Network.objects.all()
        if engine and EngineConfig.objects.filter(name=engine).exists():
            networks = networks.filter(engine=engine)
        return render(request, 'networks.html', { 'networks' : list(networks.order_by('-id').values()) })

    # Require logins. Clients will be artifically logged in
    if not request.user.is_authenticated:
        return django.http.HttpResponseRedirect('/login/')

    # Require approver credentials, unless downloading as a client
    if not client and not Profile.objects.get(user=request.user).approver:
        return django.http.HttpResponseRedirect('/index/')

    # Split out Uploads, since there is no logic to disambiguate the name
    if action.upper() == 'UPLOAD':
        return OpenBench.utils.network_upload(request, engine, name)

    # Push off all the actual effort to OpenBench.utils for all actions
    actions = {
        'DEFAULT'  : OpenBench.utils.network_default,
        'DELETE'   : OpenBench.utils.network_delete,
        'DOWNLOAD' : OpenBench.utils.network_download,
        'EDIT'     : OpenBench.utils.network_edit,
    }

    # Update the Network, if we can find one for the given name/sha256
    if (network := OpenBench.utils.network_disambiguate(engine, name)):
        return actions[action.upper()](request, engine, network)

    # Otherwise we could not find the Network, and cannot do anything
    return redirect(request, '/networks/', error='No network found with matching Sha')

def network_form(request):

    # Require logins. Clients will be artifically logged in
    if not request.user.is_authenticated:
        return django.http.HttpResponseRedirect('/login/')

    # Require approver credentials, unless downloading as a client
    if not Profile.objects.get(user=request.user).approver:
        return django.http.HttpResponseRedirect('/index/')

    # Get requests should not be reaching this point
    if request.method == 'GET':
        return render(request, 'uploadnet.html', {})

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                          CONFIGURATION MANAGEMENT                           #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

# Everything under /manage/ may be viewed by anyone. Only those with manage
# permissions may make changes, which is enforced here, as well as visually
# within the Templates, by way of the can_manage flag.

def has_manage_permissions(request):
    profile = Profile.objects.filter(user=request.user).first() if request.user.is_authenticated else None
    return bool(profile and profile.superuser)

def manage(request):
    return redirect(request, '/manage/books/')

def manage_books(request, name=None, action=None):

    can_manage = has_manage_permissions(request)

    # Without a name, all we can do is view the list of Books. The list also
    # carries the creation form, which posts back to <new name>/create/
    if not name:
        data = { 'books' : Book.objects.order_by('name'), 'can_manage' : can_manage }
        return render(request, 'manage_books.html', data)

    # Creating is the only action for a Book that does not exist yet
    if action and action.upper() == 'CREATE':
        if not can_manage:
            return redirect(request, '/manage/books/', error='You may not create Books')
        return OpenBench.utils.book_create(request, name)

    if not (book := Book.objects.filter(name=name).first()):
        return redirect(request, '/manage/books/', error='No such Book exists')

    # Anyone may view a single Book, but only Managers may change one
    if not action:
        return render(request, 'manage_book.html', { 'book' : book, 'can_manage' : can_manage })

    if not can_manage:
        return redirect(request, '/manage/books/', error='You may not modify Books')

    # Push off all the actual effort to OpenBench.utils for all actions
    actions = {
        'EDIT'   : OpenBench.utils.book_edit,
        'DELETE' : OpenBench.utils.book_delete,
    }

    if action.upper() not in actions:
        return redirect(request, '/manage/books/', error='Unknown action for a Book')

    return actions[action.upper()](request, book)

def manage_engines(request, name=None, action=None):

    can_manage = has_manage_permissions(request)

    # Without a name, all we can do is view the list of Engines. The list also
    # carries the creation form, which posts back to <new name>/create/
    if not name:
        data = { 'configs' : EngineConfig.objects.order_by('name'), 'can_manage' : can_manage }
        return render(request, 'manage_engines.html', data)

    # Creating is the only action for an Engine that does not exist yet
    if action and action.upper() == 'CREATE':
        if not can_manage:
            return redirect(request, '/manage/engines/', error='You may not modify Engines')
        return OpenBench.utils.engine_create(request, name)

    if not (config := EngineConfig.objects.filter(name=name).first()):
        return redirect(request, '/manage/engines/', error='No such Engine exists')

    # Anyone may view a single Engine, but only Managers may change one
    if not action:

        # Managers see every preset, since saving the form replaces them all
        shown_presets = config.presets if can_manage else OpenBench.presets.visible_presets(
            config.presets, request.user.id if request.user.is_authenticated else None)

        data = {
            'engine_config'     : config,
            'can_manage'        : can_manage,
            'presets'           : json.dumps(shown_presets, indent=4),
            'users'             : User.objects.order_by('username'),
        }
        return render(request, 'manage_engine.html', data)

    if not can_manage:
        return redirect(request, '/manage/engines/', error='You may not modify Engines')

    # Push off all the actual effort to OpenBench.utils for all actions
    actions = {
        'EDIT'   : OpenBench.utils.engine_edit,
        'DELETE' : OpenBench.utils.engine_delete,
    }

    if action.upper() not in actions:
        return redirect(request, '/manage/engines/', error='Unknown action for an Engine')

    return actions[action.upper()](request, config)

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                             OPENBENCH SCRIPTING                             #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

@csrf_exempt
def scripts(request):

    login(request) # All requests are attached to a User

    if request.POST['action'] == 'UPLOAD_NETWORK':
        engine = request.POST['engine']
        name   = request.POST['name']
        return networks(request, engine, 'upload', name)

    if request.POST['action'] == 'CREATE_TEST':
        return new_workload(request, "TEST")

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                              CLIENT HOOK VIEWS                              #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def verify_worker(function):

    def wrapped_verify_worker(*args, **kwargs):

        # Get the machine, assuming it exists
        try: machine = Machine.objects.get(id=int(args[0].POST['machine_id']))
        except: return JsonResponse({ 'error' : 'Bad Client Version: Bad Machine Id' })

        # Ensure the Client is using the same version as the Server
        if machine.info['client_ver'] != OPENBENCH_CONFIG['client_version']:
            expected_ver = OPENBENCH_CONFIG['client_version']
            return JsonResponse({ 'error' : 'Bad Client Version: Expected %d' % (expected_ver)})

        # Prompt the worker to soft-restart if its config is out of date
        if machine.info.get('OPENBENCH_CONFIG_CHECKSUM') != ServerState.checksum():
            return JsonResponse({ 'error' : 'Bad Client Version: Server Configuration Changed' })

        # Use the secret token as our soft verification
        if machine.secret != args[0].POST['secret']:
            return JsonResponse({ 'error' : 'Bad Client Version: Invalid Secret Token' })

        # Otherwise, carry on, and pass along the machine
        return function(*args, machine)

    return wrapped_verify_worker

@csrf_exempt
def client_version_ref(request):
    # Enough information to download the right Client
    return JsonResponse({
        'client_version'  : OPENBENCH_CONFIG['client_version' ],
        'client_repo_url' : OPENBENCH_CONFIG['client_repo_url'],
        'client_repo_ref' : OPENBENCH_CONFIG['client_repo_ref'],
    })

@csrf_exempt
def client_match_runner_version_ref(request):

    # Enough information to build the right Fastchess version
    return JsonResponse({
        'fastchess_min_version' : OPENBENCH_CONFIG['fastchess_min_version'],
        'fastchess_repo_url'    : OPENBENCH_CONFIG['fastchess_repo_url'],
        'fastchess_repo_ref'    : OPENBENCH_CONFIG['fastchess_repo_ref'],
    })

@csrf_exempt
def client_get_build_info(request):

    ## Information pulled from the config about how to build each engine.
    ## Toss in a private flag as well to indicate the need for Github Tokens.

    data = {}
    for config in EngineConfig.objects.all():
        data[config.name] = { **config.build(), 'private' : config.private }
    return JsonResponse(data)

@csrf_exempt
def client_worker_info(request):

    # Verify the User's credentials
    try: user = authenticate(request, True)
    except UnableToAuthenticate:
        return JsonResponse({ 'error' : 'Bad Credentials' })

    # Request update before creating a machine
    info         = json.loads(request.POST['system_info'])
    expected_ver = OPENBENCH_CONFIG['client_version']

    if info.get('client_ver') != expected_ver:
        return JsonResponse({ 'error' : 'Bad Client Version: Expected %d' % (expected_ver)})

    # Create a new Machine for this session
    machine = Machine(user=user, info=info)

    # Save the machine's latest information and Secret Token for this session
    machine.info   = info
    machine.secret = secrets.token_hex(32)

    # Note the Config checksum at the time of init, in case it changes
    machine.info['OPENBENCH_CONFIG_CHECKSUM'] = ServerState.checksum()

    # Tag engines that the Machine can build and/or run with binaries
    machine.info['supported'] = []
    for config in EngineConfig.objects.all():

        build = config.build()

        # Must have all CPU flags, for both Public and Private engines
        if any([flag not in machine.info['cpu_flags'] for flag in build['cpuflags']]):
            continue

        # Private engines must have, or think they have, a Git Token
        if config.private and config.name not in machine.info['tokens'].keys():
            continue

        # Public engines must have a compiler of a sufficient version
        if not config.private and config.name not in machine.info['compilers'].keys():
            continue

        # Must match the Operating Systems supported by the engine
        if machine.info['os_name'] not in build['systems']:
            continue

        # All requirements are met, and this Machine can play with the given engine
        machine.info['supported'].append(config.name)

    # Finish up
    machine.save()

    # Pass back the Machine Id, and Secret Token for this session
    return JsonResponse({ 'machine_id' : machine.id, 'secret' : machine.secret })

@csrf_exempt
def client_get_network(request, engine, name):

    # Verify the User's credentials
    try: django.contrib.auth.login(request, authenticate(request, True))
    except UnableToAuthenticate: return HttpResponse('Bad Credentials')

    # Return the requested Neural Network file for the Client
    return networks(request, engine, 'DOWNLOAD', name, client=True)

@csrf_exempt
@verify_worker
def client_get_workload(request, machine):
    return JsonResponse(get_workload(request, machine))

@csrf_exempt
@verify_worker
def client_bench_error(request, machine):

    # Find and stop the test with the bad bench
    test = Test.objects.get(id=int(request.POST['test_id']))
    test.finished = True; test.save()

    # Log the error into the Events table
    LogEvent.objects.create(
        author     = machine.user.username,
        summary    = request.POST['error'],
        log_file   = '',
        machine_id = int(request.POST['machine_id']),
        test_id    = int(request.POST['test_id']))

    return JsonResponse({})

@csrf_exempt
@verify_worker
def client_submit_nps(request, machine):

    # Update the NPS counters for the GUI views
    machine.mnps      = float(request.POST['nps'     ]) / 1e6;
    machine.dev_mnps  = float(request.POST['dev_nps' ]) / 1e6;
    machine.base_mnps = float(request.POST['base_nps']) / 1e6;
    machine.save(update_fields=['mnps', 'dev_mnps', 'base_mnps', 'updated'])

    # Pass back an empty JSON response
    return JsonResponse({})

@csrf_exempt
@verify_worker
def client_submit_error(request, machine):

    # Report an error when working on test. This could be one three kinds.
    # 1. Error building the engine. Does not compile, for whatever reason.
    # 2. Error during actual gameplay. Timeloss, Disconnect, Crash, etc.

    # Log the Error into the Events table
    event = LogEvent.objects.create(
        author     = machine.user.username,
        summary    = request.POST['error'],
        log_file   = '',
        machine_id = int(request.POST['machine_id']),
        test_id    = int(request.POST['test_id']))

    # Save the Logs to /Media/ to be viewed later
    logfile = ContentFile(request.POST['logs'])
    FileSystemStorage().save('event%d.log' % (event.id), logfile)
    event.log_file = 'event%d.log' % (event.id); event.save()

    # In strict mode, stop the test on any reported error
    if OPENBENCH_CONFIG.get('strict_mode'):
        Test.objects.filter(id=int(request.POST['test_id'])).update(finished=True)

    return JsonResponse({})

@csrf_exempt
@verify_worker
def client_submit_results(request, machine):

    # Returns {}, or { 'stop' : True }
    return JsonResponse(OpenBench.utils.update_test(request, machine))

@csrf_exempt
@verify_worker
def client_heartbeat(request, machine):

    # Force a refresh of the updated timestamp
    machine.save(update_fields=['updated'])

    # Include a 'stop' header iff the test was finished
    finished = Test.objects.filter(id=int(request.POST['test_id'])).values_list('finished', flat=True).first()

    return JsonResponse([{}, { 'stop' : True }][bool(finished)])

@csrf_exempt
@verify_worker
def client_submit_nps_stats(request, _):

    result_id = int(request.POST['result_id'])

    # No risk from concurrent access
    Result.objects.filter(id=result_id).update(
        dev_nodes        = F('dev_nodes'       ) + int(request.POST['dev_nodes'       ]),
        dev_time         = F('dev_time'        ) + int(request.POST['dev_time'        ]),
        dev_time_scaled  = F('dev_time_scaled' ) + int(request.POST['dev_time_scaled' ]),
        base_nodes       = F('base_nodes'      ) + int(request.POST['base_nodes'      ]),
        base_time        = F('base_time'       ) + int(request.POST['base_time'       ]),
        base_time_scaled = F('base_time_scaled') + int(request.POST['base_time_scaled']),
        updated          = timezone.now(),
    )

    return JsonResponse({})

@csrf_exempt
@verify_worker
def client_submit_pgn(request, machine):

    with transaction.atomic():

        # Format: test.result.book-index.pgn.bz2
        pgn            = PGN()
        pgn.test_id    = int(request.POST['test_id']   )
        pgn.result_id  = int(request.POST['result_id'] )
        pgn.book_index = int(request.POST['book_index'])
        pgn.save()

        # Save the .pgn.bz2 to /Media/
        FileSystemStorage().save(pgn.filename(), ContentFile(request.FILES['file'].read()))

    return JsonResponse({})

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                                                                             #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def api_response(data):
    return HttpResponse(json.dumps(data, indent=4), content_type='application/json')

@csrf_exempt
def api_authenticate(request, require_enabled=False):

    try:

        # Force requiring an enabled user when require_login_to_view is set
        require_enabled = require_enabled or OPENBENCH_CONFIG['require_login_to_view']

        # Don't require a login for Public frameworks
        if not require_enabled:
            return True

        # Request is made from a browser, and is already logged in
        if request.user.is_authenticated:
            return Profile.objects.get(user=request.user).enabled

        # Request might be made from the command line. Check the headers
        user = django.contrib.auth.authenticate(
            username=request.POST['username'], password=request.POST['password'])
        return Profile.objects.get(user=user).enabled

    except Exception:
        import traceback
        traceback.print_exc()
        return False

@csrf_exempt
def api_configs(request, engine=None):

    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    if engine == None:
        engines = list(EngineConfig.objects.filter(enabled=True).order_by('name').values_list('name', flat=True))
        books   = {
            book.name : { 'sha' : book.sha, 'source' : book.source }
            for book in Book.objects.filter(enabled=True).order_by('name')
        }
        return api_response({ 'engines' : engines, 'books' : books })

    if (config := EngineConfig.objects.filter(name=engine).first()):
        user_id = request.user.id if request.user.is_authenticated else None
        return api_response(OpenBench.model_utils.engine_config_to_dict(config, user_id))

    return api_response({ 'error' : 'Engine not found. Check /api/config/ for a full list' })

@csrf_exempt
def api_presets(request, engine, preset_type=None, action=None):

    # GET  api/presets/<engine>/                 -> every type of preset, in order
    # GET  api/presets/<engine>/<type>/          -> just the one type
    # POST api/presets/<engine>/<type>/          -> save a preset
    # POST api/presets/<engine>/<type>/order/    -> reorder and delete presets
    #
    # The <type> is one of test, tune, or datagen. Writes come from the workload
    # page, and so require a login and a CSRF token. See OpenBench/presets.py

    try:

        if request.method == 'GET':

            if not api_authenticate(request):
                raise OpenBench.presets.PresetError('API requires authentication for this server', 403)

            user_id = request.user.id if request.user.is_authenticated else None
            return api_response(OpenBench.presets.read_presets(engine, preset_type, user_id))

        if request.method != 'POST':
            raise OpenBench.presets.PresetError('Unsupported request', 405)

        profile = Profile.objects.filter(user=request.user).first() if request.user.is_authenticated else None
        if not profile or not profile.enabled:
            raise OpenBench.presets.PresetError('Only enabled users can change presets', 403)

        return api_response(OpenBench.presets.write_presets(
            engine, preset_type, action, request.body, request.user, has_manage_permissions(request)))

    except OpenBench.presets.PresetError as error:
        return JsonResponse({ 'error' : error.message }, status=error.status)

@csrf_exempt
def api_networks(request, engine):

    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    if EngineConfig.objects.filter(name=engine).exists():

        default = None
        if (network := Network.objects.filter(engine=engine, default=True).first()):
            default = OpenBench.model_utils.network_to_dict(network)

        networks = [
            OpenBench.model_utils.network_to_dict(network)
            for network in Network.objects.filter(engine=engine)
        ]

        return api_response({ 'default' : default, 'networks' : networks })

    else:
        return api_response({ 'error' : 'Engine not found. Check /api/config/ for a full list' })

@csrf_exempt
def api_network_download(request, engine, identifier, compressed=False):

    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    if not api_authenticate(request, require_enabled=True):
        return api_response({ 'error' : 'API requires authentication for this endpoint' })

    if (network := Network.objects.filter(engine=engine, sha256=identifier).first()):
        return OpenBench.utils.network_download(request, engine, network, compressed)

    if (network := Network.objects.filter(engine=engine, name=identifier).first()):
        return OpenBench.utils.network_download(request, engine, network, compressed)

    return api_response({ 'error' : 'Engine not found. Check /api/config/ for a full list' })

@csrf_exempt
def api_network_delete(request, engine, identifier):

    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    if not api_authenticate(request, require_enabled=True):
        return api_response({ 'error' : 'API requires authentication for this endpoint' })

    if not (network := OpenBench.utils.network_disambiguate(engine, identifier)):
        return api_response({ 'error' : 'Network %s for Engine %s not found' % (identifier, engine) })

    message, success = OpenBench.model_utils.network_delete(network)
    return api_response({ 'success' if success else 'error' : message })

@csrf_exempt
def api_build_info(request):

    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    data = {}
    for config in EngineConfig.objects.filter(enabled=True).order_by('name'):
        data[config.name] = OpenBench.model_utils.engine_config_to_dict(config)

    for network in Network.objects.filter(default=True):

        if network.engine not in data:
            continue

        data[network.engine]['network'] = {
            'sha'     : network.sha256,
            'name'    : network.name,
            'author'  : network.author,
            'created' : str(network.created)
        }

    return api_response(data)

@csrf_exempt
def api_pgns(request, pgn_id):

    # 0. Make sure the request has the correct permissions
    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    # 1. Make sure the workload actually exists for the requested PGN
    try: workload = Test.objects.get(pk=pgn_id)
    except: return api_response({ 'error' : 'Requested Workload Id does not exist' })

    # 2. Make sure there actually is a PGN attached to the Workload
    pgn_path = FileSystemStorage().path('PGNs/%d.pgn.tar' % (pgn_id))
    if not os.path.exists(pgn_path):
        return api_response({ 'error' : 'Unable to find PGN for Workload #%d' % (pgn_id) })

    # 3. Make sure the workload is not currently running
    if not workload.finished:
        return api_response({ 'error' : 'PGNs cannot be downloaded while the Workload is active' })

    # 4. Make sure no active workers are still on this workload
    if OpenBench.utils.getRecentMachines().filter(workload=pgn_id):
        return api_response({ 'error' : 'Some machines are still on this Workload. Try again shortly' })

    # 5. Make sure there are no pending .pgn.bz2 files to be processed
    if PGN.objects.filter(test_id=pgn_id).filter(processed=False):
        return api_response({ 'error' : 'Still processing individual PGNs into the archive. Try again shortly' })

    # Craft the download HTML response
    return OpenBench.utils.media_download_response(pgn_path, '%d.pgn.tar' % (pgn_id), -1)

@csrf_exempt
def api_spsa(request, workload_id, query):

    # 0. Make sure the request has the correct permissions
    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    # 1. Make sure the workload actually exists for the requested SPSA session
    try: workload = Test.objects.get(pk=workload_id)
    except: return api_response({ 'error' : 'Requested Workload Id does not exist' })

    if query == 'inputs':
        return HttpResponse(OpenBench.spsa_utils.spsa_original_input(workload), content_type='text/plain')

    if query == 'outputs':
        return HttpResponse(OpenBench.spsa_utils.spsa_optimal_values(workload), content_type='text/plain')

    if query == 'digest':
        return HttpResponse(OpenBench.spsa_utils.spsa_param_digest(workload), content_type='text/plain')

    if query == 'perturbation':
        return api_response({ 'perturbation' : OpenBench.spsa_utils.spsa_workload_assignment_dict(workload, 4) })

    valid_endpoints = [ 'inputs', 'outputs', 'digest', 'perturbation' ]
    return api_response({ 'error' : 'Valid /query/ endpoints are: [ %s ]' % (', '.join(valid_endpoints)) })

@csrf_exempt
def api_workload(request, workload_id, query):

    # 0. Make sure the request has the correct permissions
    if not api_authenticate(request):
        return api_response({ 'error' : 'API requires authentication for this server' })

    # 1. Make sure the workload actually exists for the requested query
    try: workload = Test.objects.get(pk=workload_id)
    except: return api_response({ 'error' : 'Requested Workload Id does not exist' })

    if query == 'results':
        return JsonResponse({ 'results' : fetch_results(workload_id) })

    if query == 'info':
        return api_response({ 'info' : OpenBench.model_utils.workload_to_dict(workload) })

    if query == 'summary':
        return api_response({ 'summary' : fetch_result_summaries(workload) })

    valid_endpoints = [ 'results', 'info', 'summary' ]
    return api_response({ 'error' : 'Valid /query/ endpoints are: [ %s ]' % (', '.join(valid_endpoints)) })

# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #
#                                BUSINESS VIEWS                               #
# # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # # #

def buyEthereal(request):
    return render(request, 'buyEthereal.html')
