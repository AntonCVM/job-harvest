# Tab completion for harvest in fish. It activates on its own: the .envrc exports
# PROJECT_FISH_COMPLETIONS and fish.nix's generic handler adds this directory to
# $fish_complete_path while the project is loaded. Nothing to link or install.
# Why that mechanism exists is in the project-setup skill, "Tab-completions the project ships".
#
# What changes with use is not written here: the event catalog and the source catalog are
# asked of the command itself, and notes, origins and companies are read from <data>/notes/postings/.
# So extending `[events]` in config.toml or recording a posting shows up in Tab without touching this.
# What is written here (subcommands, options, argparse's `choices`) is watched by
# tests/test_completions.py: if the CLI declares something missing here, the test fails.
#
# When editing this file: fish has already autoloaded it, and reloading it takes `source` (or a new shell).

# The same rules as harvest.config: the variable, else XDG, else ~/.config or ~/.local/share.
function __harvest_config
    if set -q HARVEST_CONFIG; and test -n "$HARVEST_CONFIG"
        echo $HARVEST_CONFIG
    else if set -q XDG_CONFIG_HOME; and test -n "$XDG_CONFIG_HOME"
        echo $XDG_CONFIG_HOME/job-harvest
    else
        echo ~/.config/job-harvest
    end
end

function __harvest_notes_dir
    if set -q HARVEST_DATA; and test -n "$HARVEST_DATA"
        echo $HARVEST_DATA/notes
    else if set -q XDG_DATA_HOME; and test -n "$XDG_DATA_HOME"
        echo $XDG_DATA_HOME/job-harvest/notes
    else
        echo ~/.local/share/job-harvest/notes
    end
end

# `harvest status log` and `harvest company log` share a name: the group decides what to complete.
function __harvest_in --argument-names group sub --description 'harvest <group> … <sub>'
    __fish_seen_subcommand_from $group; and __fish_seen_subcommand_from $sub
end

function __harvest_group --description 'status or company: which catalog the events come from'
    __fish_seen_subcommand_from company; and echo company; or echo status
end

function __harvest_events
    harvest (__harvest_group) events --tsv 2>/dev/null | string replace -r '\t[^\t]*\t' \t
end

function __harvest_fields --description 'Attributes of the event already on the line, with their values if closed'
    for l in (harvest (__harvest_group) events --tsv 2>/dev/null)
        set -l f (string split \t -- $l)
        contains -- $f[1] (commandline -opc); or continue
        for field in (string split , -- $f[2] | string match -v '')
            # "via=ats|email": closed vocabulary, one candidate per value; "when": free
            set -l parts (string split -m1 = -- $field)
            if test (count $parts) -eq 2
                for v in (string split '|' -- $parts[2])
                    printf '%s=%s\t%s\n' $parts[1] $v 'catalog value'
                end
            else
                printf '%s=\n' $field
            end
        end
    end
end

function __harvest_notes --description 'Posting notes, with their status'
    for f in (__harvest_notes_dir)/postings/*.md
        test -e $f; or continue
        set -l e (string replace -r '^status: ' '' -- (grep -m1 '^status:' $f))
        printf '%s\t%s\n' (string replace -r '\.md$' '' (basename $f)) $e
    end
end

function __harvest_companies --description 'Companies: those with a note and those the postings link to'
    for f in (__harvest_notes_dir)/companies/*.md
        test -e $f; or continue
        set -l p (string replace -r '^priority: ' '' -- (grep -m1 '^priority:' $f))
        printf '%s\tnote%s\n' (string replace -r '\.md$' '' (basename $f)) \
            (test -n "$p"; and echo ", priority $p")
    end
    __harvest_fm company
end

function __harvest_criteria --description 'Signal criteria, from the catalog'
    harvest company events --tsv 2>/dev/null | string match -r '^signal\t.*' \
        | string match -rg 'criterion=([^,\t]*)' | string split '|'
end

function __harvest_fm --argument-names field --description 'Values of a frontmatter field in the notes, with how many use it'
    string replace -rf "^$field: \"?(?:\[\[)?([^\"\]]+?)(?:\]\])?\"?\$" '$1' -- \
        (cat (__harvest_notes_dir)/postings/*.md 2>/dev/null) \
        | sort | uniq -c | sort -rn \
        | string replace -r '^\s*(\d+) (.*)$' '$2\t$1 notes'
end

function __harvest_sources --description 'Source types from the catalog, ready for the identifier'
    harvest status sources --tsv 2>/dev/null | string replace -r '^([^\t]+)\t' '$1:\t'
end

function __harvest_refs --argument-names dir --description 'The log lines of the note already on the line'
    test -n "$dir"; or set dir postings
    set -l pattern (commandline -opc)[4]
    set -l notes (__harvest_notes_dir)/$dir/*$pattern*.md
    test (count $notes) -eq 1; or return
    for l in (string match -r '^- \d{4}-\d{2}-\d{2} .*' -- (cat $notes[1]))
        set -l ref (string match -rg '^- (\d{4}-\d{2}-\d{2} [a-z][\w-]*(?:#\d+)?)' -- $l)
        if string match -rq '^- \S+ \S+ \([^)]*source: ' -- $l
            printf '%s\talready sourced\n' $ref
        else
            printf '%s\tno source\n' $ref
        end
    end
end

function __harvest_dates --description 'Dates by hand: today and a few going back'
    printf '%s\ttoday\n' (date +%F)
    for d in 7 14 30
        set -l f (date -d "$d days ago" +%F 2>/dev/null); or continue
        printf '%s\t%s days ago\n' $f $d
    end
    printf '%s\tstart of month\n' (date +%Y-%m-01)
end

function __harvest_categories --description 'Application categories: one per CV, from profile.toml'
    string match -rg '^categories\s*=\s*\[(.*)\]' <(__harvest_config)/profile.toml \
        | string split , | string trim | string trim -c '"' | string match -v ''
end

function __harvest_languages --description 'CV languages, from profile.toml; the first is the primary'
    set -l langs (string match -rg '^languages\s*=\s*\[(.*)\]' <(__harvest_config)/profile.toml \
        | string split , | string trim | string trim -c '"' | string match -v '')
    test (count $langs) -gt 0; or set langs en
    printf '%s\n' $langs
end

# `harvest status` on its own (the dashboard) or with a specific subcommand.
function __harvest_dashboard --description 'harvest status, no subcommand yet'
    __fish_seen_subcommand_from status
    and not __fish_seen_subcommand_from log rebuild link describe sources events summary show
end
function __harvest_filters --description 'harvest status or status summary: they take the filters'
    __harvest_dashboard; or __fish_seen_subcommand_from summary
end

complete -c harvest -f
complete -c harvest -s h -l help -d Help

# Subcommands
complete -c harvest -n __fish_use_subcommand -a companies -d 'List of target companies'
complete -c harvest -n __fish_use_subcommand -a detect -d 'Careers page and ATS of each company'
complete -c harvest -n __fish_use_subcommand -a boards -d 'Where each company lists its postings'
complete -c harvest -n __fish_use_subcommand -a jobs -d 'Reads the boards: new postings → notes'
complete -c harvest -n __fish_use_subcommand -a ingest -d 'LinkedIn captures → notes'
complete -c harvest -n __fish_use_subcommand -a note -d 'Posting from outside the automatic sources → note'
complete -c harvest -n __fish_use_subcommand -a status -d 'Tracking: dashboard, summary, log'
complete -c harvest -n __fish_use_subcommand -a platforms -d 'Which ATS is behind each application, with proof'
complete -c harvest -n __fish_use_subcommand -a account -d 'Accounts on job portals: passwords nobody reads'
complete -c harvest -n __fish_use_subcommand -a form -d 'Application forms, copied while filling them in'
complete -c harvest -n __fish_use_subcommand -a cheatsheet -d 'Question → current answer per category'
complete -c harvest -n __fish_use_subcommand -a company -d 'Company notes: boards, analysis, priority'
complete -c harvest -n __fish_use_subcommand -a cv -d 'Which CVs exist, or the exact path of one'
complete -c harvest -n __fish_use_subcommand -a profile -d 'Your search: mailbox, CV categories, criteria'
complete -c harvest -n __fish_use_subcommand -a paths -d 'Where your profile and your data live'

# cv [category] --format --photo --lang
complete -c harvest -n '__fish_seen_subcommand_from cv; and test (count (commandline -opc)) -eq 2' \
    -a '(__harvest_categories)'
complete -c harvest -n '__fish_seen_subcommand_from cv' -l format -x -a 'md pdf docx html txt' \
    -d 'md is the source; the others, compiled'
complete -c harvest -n '__fish_seen_subcommand_from cv' -l photo -x -a 'no yes' -d 'With or without a photo'
complete -c harvest -n '__fish_seen_subcommand_from cv' -l lang -x -a '(__harvest_languages)' \
    -d 'CV language (default: the primary)'

# company
set -l __company '__fish_seen_subcommand_from company; and not __fish_seen_subcommand_from list show log link rebuild events'
complete -c harvest -n $__company -a list -d 'The company notes, with priority and boards'
complete -c harvest -n $__company -a show -d 'One company: boards, postings and log'
complete -c harvest -n $__company -a log -d 'Records a company event; creates the note'
complete -c harvest -n $__company -a link -d 'Sets the source of an existing entry'
complete -c harvest -n $__company -a rebuild -d 'Re-projects the frontmatter from the log'
complete -c harvest -n $__company -a events -d 'The events that apply to a company'
complete -c harvest -n '__harvest_in company list' -l check -d 'Audits logs and frontmatter'
complete -c harvest -n '__harvest_in company list' -l review -d 'Only those with a changed page not yet reviewed'
complete -c harvest -n '__harvest_in company list' -l criterion -x -a '(__harvest_criteria)' \
    -d 'Only those with some signal for that criterion'
complete -c harvest -n '__harvest_in company list' -l balance -d 'Sorts by signals for minus signals against'
complete -c harvest -n '__harvest_in company link; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_companies)'
complete -c harvest -n '__harvest_in company link; and test (count (commandline -opc)) -eq 4' \
    -a '(__harvest_refs companies)'
complete -c harvest -n '__harvest_in company link; and test (count (commandline -opc)) -eq 5' \
    -a '(__harvest_sources)'
complete -c harvest -n '__harvest_in company show; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_companies)'
complete -c harvest -n '__harvest_in company rebuild' -a '(__harvest_companies)'
complete -c harvest -n '__harvest_in company log; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_companies)'
complete -c harvest -n '__harvest_in company log' -l name -x \
    -d 'For a company neither in the list nor in any posting'

# form save <note>
complete -c harvest -n '__fish_seen_subcommand_from form; and not __fish_seen_subcommand_from save' \
    -a save -d 'Saves the copy of what the form asked for'
complete -c harvest -n '__fish_seen_subcommand_from save; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_notes)'
complete -c harvest -n '__fish_seen_subcommand_from save' -l file -r -F -d 'The copy as JSON; - for stdin'

# account list | create <site> --url --user | fill <site> --page --field --connect
complete -c harvest -n '__fish_seen_subcommand_from account; and not __fish_seen_subcommand_from list create fill' \
    -a list -d 'Site, user and URL of every account'
complete -c harvest -n '__fish_seen_subcommand_from account; and not __fish_seen_subcommand_from list create fill' \
    -a create -d 'Generates the password and stores it in the database'
complete -c harvest -n '__fish_seen_subcommand_from account; and not __fish_seen_subcommand_from list create fill' \
    -a fill -d 'Types the password into dev-browser fields'
complete -c harvest -n '__fish_seen_subcommand_from account; and __fish_seen_subcommand_from create' -l url -x \
    -d 'Where one logs in'
complete -c harvest -n '__fish_seen_subcommand_from account; and __fish_seen_subcommand_from create' -l user -x \
    -d 'What one logs in with'
complete -c harvest -n '__fish_seen_subcommand_from account; and __fish_seen_subcommand_from fill' -l page -x \
    -d 'dev-browser tab: name or id'
complete -c harvest -n '__fish_seen_subcommand_from account; and __fish_seen_subcommand_from fill' -l field -x \
    -d 'The field selector; repeatable'
complete -c harvest -n '__fish_seen_subcommand_from account; and __fish_seen_subcommand_from fill' -l connect -x \
    -d "The browser's CDP"

# cheatsheet
complete -c harvest -n '__fish_seen_subcommand_from cheatsheet' -l category -x -a '(__harvest_categories)' \
    -d 'Only that category (the CV handed in)'
complete -c harvest -n '__fish_seen_subcommand_from cheatsheet' -l key -x -d 'Substring of the key'

# platforms
complete -c harvest -n '__fish_seen_subcommand_from platforms' -l note -x -a '(__harvest_notes)' \
    -d 'Only the notes whose file name contains this'

# companies
set -l __companies '__fish_seen_subcommand_from companies; and not __fish_seen_subcommand_from pull list'
complete -c harvest -n $__companies -a pull -d 'Downloads the Mapa TIC Galicia → <data>/mapatic.csv'
complete -c harvest -n $__companies -a list -d 'The merged list: mapatic + detected + manual'
complete -c harvest -n '__fish_seen_subcommand_from list' -l json -d 'JSON, for automations'
complete -c harvest -n '__fish_seen_subcommand_from detect jobs boards; or __harvest_in companies list' \
    -l only -x -d 'Substring of the slug'

# status: subcommands
complete -c harvest -n __harvest_dashboard -a summary -d 'Funnel, rates, timings, submissions per week'
complete -c harvest -n __harvest_dashboard -a show -d 'A whole note, with its log'
complete -c harvest -n __harvest_dashboard -a log -d 'Records an event; it decides the transition'
complete -c harvest -n __harvest_dashboard -a rebuild -d 'Re-projects the frontmatter from the log'
complete -c harvest -n __harvest_dashboard -a link -d 'Sets the source of an existing entry'
complete -c harvest -n __harvest_dashboard -a describe -d 'Sets the description of a note without one'
complete -c harvest -n __harvest_dashboard -a events -d 'The event catalog'
complete -c harvest -n __harvest_dashboard -a sources -d 'The catalog of source types'

# status (dashboard)
complete -c harvest -n __harvest_dashboard -l check -d 'Audits log and frontmatter; exits with 1 if something does not add up'
complete -c harvest -n __harvest_dashboard -l all -d 'Also unfolds the closed ones'
complete -c harvest -n __harvest_dashboard -l tsv -d 'One row per note, for spreadsheets'

# Filters: status and status summary
complete -c harvest -n __harvest_filters -l status -x -d Repeatable -a '
    detected\t"Seen, not applied to"
    applied\t"Sent, waiting"
    active\t"A person is waiting for something from you"
    closed\t"Finished, with an outcome"'
complete -c harvest -n __harvest_filters -l outcome -x -d 'Repeatable (closed ones)' -a '
    discarded\t"You discarded it without applying"
    rejected\t"They said no"
    no-response\t"Given up on"
    withdrawn\t"You withdrew it, or it disappeared"
    accepted\t"Offer accepted"'
complete -c harvest -n __harvest_filters -l company -x -a '(__harvest_fm company)' -d 'Substring of the slug'
complete -c harvest -n __harvest_filters -l origin -x -a '(__harvest_fm origin)' -d 'Where it was found'
complete -c harvest -n __harvest_filters -l search -x -d 'Substring of the title, company or file'
complete -c harvest -n __harvest_filters -l title -x -a 'junior jr senior lead' -d 'Repeatable: substring of the title only'
complete -c harvest -n __harvest_filters -l since -x -a '(__harvest_dates)' -d 'Detected since (YYYY-MM-DD)'
complete -c harvest -n __harvest_filters -l until -x -a '(__harvest_dates)' -d 'Detected until (YYYY-MM-DD)'
complete -c harvest -n __harvest_filters -l idle -x -d 'Minimum days without moving' -a '
    7\t"one week"
    14\t"two weeks"
    21\t"three weeks: candidates for silence"
    30\t"one month"'

# status summary
complete -c harvest -n '__fish_seen_subcommand_from summary' -l weeks -x -a '4 8 12 26' \
    -d 'Weeks in the weekly table'

# status show <note>
complete -c harvest -n '__harvest_in status show; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_notes)'

# status log <note> <event> and company log <company> <event>: the event, from each one's catalog
complete -c harvest -n '__harvest_in status log; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_notes)'
complete -c harvest -n '__fish_seen_subcommand_from log; and test (count (commandline -opc)) -ge 4' \
    -a '(__harvest_events)'
complete -c harvest -n '__fish_seen_subcommand_from log' -l field -x -a '(__harvest_fields)' \
    -d 'Event attribute; without a value it stays as "?"'
complete -c harvest -n '__fish_seen_subcommand_from log' -l source -x -a '(__harvest_sources)' \
    -d 'Where the fact comes from (type:identifier)'
complete -c harvest -n '__fish_seen_subcommand_from log' -l detail -x -d 'The nuance, in prose'
complete -c harvest -n '__fish_seen_subcommand_from log' -l date -x -a '(__harvest_dates)' \
    -d 'YYYY-MM-DD of the fact'

# status rebuild [note]
complete -c harvest -n '__harvest_in status rebuild' -a '(__harvest_notes)'

# status link <note> <ref> <type:id>
complete -c harvest -n '__harvest_in status link; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_notes)'
complete -c harvest -n '__harvest_in status link; and test (count (commandline -opc)) -eq 4' \
    -a '(__harvest_refs)'
complete -c harvest -n '__harvest_in status link; and test (count (commandline -opc)) -eq 5' \
    -a '(__harvest_sources)'
complete -c harvest -n '__fish_seen_subcommand_from link' -l replace -d 'If it already had a source'

# status describe <note>
complete -c harvest -n '__harvest_in status describe; and test (count (commandline -opc)) -eq 3' \
    -a '(__harvest_notes)'
set -l __describe '__harvest_in status describe'
complete -c harvest -n $__describe -l description -r -F -d 'File with the text; - for stdin'
complete -c harvest -n $__describe -l source -x -a '(__harvest_sources)' \
    -d 'Where the text comes from (type:identifier)'
complete -c harvest -n $__describe -l data -x -d 'Who copied it' -a '
    manual\t"Copied by hand"
    llm\t"Copied by an LLM"'

# status events / sources
complete -c harvest -n '__fish_seen_subcommand_from events sources' -l tsv -d 'Format for scripts'

# note
set -l __note '__fish_seen_subcommand_from note'
complete -c harvest -n $__note -l company -x -d 'Company name'
complete -c harvest -n $__note -l title -x -d 'Job title'
complete -c harvest -n $__note -l url -x -d "The posting's URL (its identity)"
complete -c harvest -n $__note -l origin -x -a '(__harvest_fm origin)' -d 'Where you found it'
complete -c harvest -n $__note -l data -x -d 'Who entered the data' -a '
    manual\t"Data entered by hand"
    llm\t"Extracted by an LLM"'
complete -c harvest -n $__note -l description -r -F -d 'File with the text; - for stdin'
complete -c harvest -n $__note -l location -x -a '(__harvest_fm location)'
complete -c harvest -n $__note -l work-mode -x -a "'En remoto' Híbrido Presencial"
complete -c harvest -n $__note -l employment -x -a '(__harvest_fm employment)'
complete -c harvest -n $__note -l published -x -a '(__harvest_dates)' -d YYYY-MM-DD
complete -c harvest -n $__note -l expires -x -d YYYY-MM-DD
complete -c harvest -n $__note -l recruiter -x
complete -c harvest -n $__note -l ats-url -x -d 'Where one applies, if not the --url'

# Common
complete -c harvest -n '__fish_seen_subcommand_from jobs ingest note log rebuild link describe platforms boards save' -l dry-run \
    -d 'Shows what it would do, without writing'
complete -c harvest -n '__harvest_filters; or __fish_seen_subcommand_from show log rebuild link describe events sources note platforms boards jobs save cheatsheet list cv' \
    -l json -d 'JSON, for automations'

# ingest --watch: the service that ingests new captures (scripts/services/)
complete -c harvest -n '__fish_seen_subcommand_from ingest' -l watch -d 'Does not exit: ingests every capture that arrives'
