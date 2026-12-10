#!/usr/bin/env python3
# Copyright (c) 2026 WebCpp.org
#
# Distributed under the Boost Software License, Version 1.0. (See
# accompanying file LICENSE_1_0.txt or copy at
# https://www.boost.org/LICENSE_1_0.txt)

"""The rules of tools/lint/lint.sh that read a file the way its language does, not line by line.

Usage: rules.py <rule> < paths

The paths, relative to the current directory and separated by NUL bytes, come on the standard
input, and the rule reads those it applies to. Each finding is printed as `path:line: message`.
Exit 0 when there is none, 1 when there is one, 2 on a usage error.

  licence             every source file opens with the WebCpp.org licence notice: C++,
                      JavaScript, AsciiDoc, Python, shell, Jam, YAML and HTML;
  raw-rules           a library's test or example Jamfile declares its programs only with the
                      rules of tools/webcpp.jam;
  doc-comments        a Doc Comment uses only the commands webcpp allows, no bare @, and no
                      colon after a reference;
  doc-code-spans      no code span of a Doc Comment holds __X__ unescaped, which MrDocs shows
                      as a bold X;
  bare-throw          a library's public header raises an exception through
                      boost::throw_exception alone, never with a bare throw or throw;
  line-length         no line of a Python file is longer than 100 columns, .clang-format's
                      ColumnLimit;
  blank-lines         two blank lines come before a top-level def or class of a Python file,
                      and before its decorators and the comments just above it;
  jam-comments        no comment line of a Jam file is longer than 80 columns, the width Jam
                      comments are wrapped at;
  native-exists       every path.exists of a Jam file is given [ path.native ... ];
  octal-escapes       no octal escape of a C or C++ literal is followed by a decimal digit, which
                      MSVC's warning C4125 refuses;
  changelog           a library's changelog and a version's release notes keep AGENTS.md
                      chapter 5's form, every line a bullet in it;
  include-boundaries  a library keeps to the include boundaries its own
                      libs/<name>/meta/include-boundaries.json declares, when it has one;
  nodiscard-results   a library whose libs/<name>/meta/lint.json asks for it declares every
                      function of its headers that returns boost::system::result, or an alias
                      of it, [[nodiscard]]: a namespace's or a class's, not a local of a
                      function's body written with parentheses.
"""

from __future__ import annotations

import ast
import fnmatch
import json
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath

# tools/release, whose changelog.py the rule changelog reads, imported by that rule alone so
# that a fault of it fails no other rule.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'release'))

Finding = tuple[str, int, str]

# The notice, without its comment markers. The year may be any year, or a range of years.
COPYRIGHT = re.compile(r'Copyright \(c\) \d{4}(-\d{4})? WebCpp\.org')
NOTICE = ('',
          'Distributed under the Boost Software License, Version 1.0. (See',
          'accompanying file LICENSE_1_0.txt or copy at',
          'https://www.boost.org/LICENSE_1_0.txt)')


# The marker of a comment that a line opens and that runs on until it is closed, the notice's
# lines inside it as they are: HTML's.
BLOCK_MARKERS = ('<!--',)


def comment_marker(path: str) -> str | None:
    """The comment marker the notice takes in the file at path, or None when it needs none: //
    before each line in C++, JavaScript and AsciiDoc, # in Python, shell, Jam and YAML, and in
    HTML <!--, a line of its own that opens the comment the notice's lines are in."""
    name = PurePosixPath(path).name
    if name.endswith(('.hpp', '.cpp', '.mjs', '.js', '.adoc')):
        return '//'
    if name.endswith(('.py', '.sh', '.jam', '.yml', '.yaml')) or name in ('Jamroot', 'Jamfile'):
        return '#'
    if name.endswith('.html'):
        return '<!--'
    return None


def licence(path: str, text: str) -> Iterator[Finding]:
    """A source file opens with the notice, after its #! line when it has one: each line of the
    notice after its comment marker, or, in HTML, the marker alone on the first line and the
    notice's lines as they are, inside the comment it opens."""
    marker = comment_marker(path)
    if marker is None:
        return
    lines = text.splitlines()
    first = 1 if lines and lines[0].startswith('#!') else 0
    block = marker in BLOCK_MARKERS
    prefix = '' if block else f'{marker} '
    expected = [None, *(f'{prefix}{line}' if line else prefix.rstrip() for line in NOTICE)]
    if block:
        expected.insert(0, marker)
    for number, wanted in enumerate(expected, first):
        line = lines[number] if number < len(lines) else ''
        if wanted is None:
            matches = line.startswith(prefix) and COPYRIGHT.fullmatch(
                line[len(prefix):]) is not None
        else:
            matches = line == wanted
        if not matches:
            opening = (f'"{marker}" on a line of its own, then "Copyright (c) 2026 WebCpp.org"'
                       if block else f'"{marker} Copyright (c) 2026 WebCpp.org"')
            yield (path, number + 1, f'the file does not open with the licence notice, {opening} '
                   f'and the Boost Software License; this line reads {line!r}')
            return


# b2's rules that declare a program, each with the rule of tools/webcpp.jam that replaces it.
RAW_RULES = {
    'run': 'webcpp.run',
    'run-fail': 'webcpp.run-fail',
    'compile': 'webcpp.compile',
    'compile-fail': 'webcpp.compile-fail',
    'exe': 'webcpp.example, webcpp.run or webcpp.serve',
    'unit-test': 'webcpp.boost-test',
    'link': 'webcpp.link',
    'link-fail': 'webcpp.link-fail',
}

# The names b2 loads as a directory's Jamfile.
JAMFILE = re.compile(r'[Bb]uild\.jam|[Jj]amfile(\.v2|\.jam)?')

# Where a library's test and example Jamfiles are: under libs/<name>/test and example, and
# under the same directories of a fixture library, which the tests of the build place in libs/.
LIBRARY_JAMFILE = re.compile(r'(libs|tools/test/fixtures)/[^/]+/(test|example)/.+')

# The tokens after which a Jam statement starts, whose first token is the rule it invokes; `[`
# starts an invocation inside a statement.
STATEMENT_STARTS = {';', '{', '}', '[', 'else'}

# The second token of a statement that assigns the variable its first token names (`run = 1 ;`,
# `run on $(target) = 1 ;`) rather than invoke the rule of that name.
ASSIGNMENTS = {'=', '+=', '-=', '?=', 'default', 'on'}


def jam_tokens(text: str) -> Iterator[tuple[str, int]]:
    """Each token of the Jam text with the line it starts on, without comments, # to the end of
    the line or #| to |#.

    The body of an actions block is shell text: it is skipped, and its closing brace is the token
    that ends the block."""
    position = 0
    line = 1
    previous = ';'
    while position < len(text):
        character = text[position]
        if character.isspace():
            line += character == '\n'
            position += 1
            continue
        if text.startswith('#|', position):
            # A block comment, to its |#, which b2 reads as Jam's.
            end = text.find('|#', position + 2)
            end = len(text) if end < 0 else end + 2
            line += text.count('\n', position, end)
            position = end
            continue
        if character == '#':
            end = text.find('\n', position)
            position = len(text) if end < 0 else end
            continue
        start, quoted = line, False
        token = position
        while position < len(text) and (quoted or not text[position].isspace()):
            if text[position] == '\\':
                position += 1
            elif text[position] == '"':
                quoted = not quoted
            line += text[position:position + 1] == '\n'
            position += 1
        word = text[token:position]
        yield word, start
        if word == 'actions' and previous in STATEMENT_STARTS:
            depth = 0
            while position < len(text):
                character = text[position]
                line += character == '\n'
                position += 1
                if character == '{':
                    depth += 1
                elif character == '}' and depth > 0:
                    depth -= 1
                    if depth == 0:
                        break
            word = '}'
            yield word, line
        previous = word


def raw_rules(path: str, text: str) -> Iterator[Finding]:
    """A library's test or example Jamfile invokes none of b2's rules that declare a program, as
    a statement or inside [ ], bare or through a module other than webcpp (testing.run). A
    statement that assigns a variable of that name invokes nothing."""
    if not JAMFILE.fullmatch(PurePosixPath(path).name) or not LIBRARY_JAMFILE.fullmatch(path):
        return
    tokens = list(jam_tokens(text))
    statement = True
    case_pattern = False
    for index, (word, line) in enumerate(tokens):
        following = tokens[index + 1][0] if index + 1 < len(tokens) else ''
        if statement and following not in ASSIGNMENTS:
            # Jam removes the quotes of a token: "run" invokes run.
            module, _, rule = word.replace('"', '').rpartition('.')
            if rule in RAW_RULES and module != 'webcpp':
                yield (path, line, f'{word} is b2\'s own rule; a test or example Jamfile declares '
                       f'its programs with the rules of tools/webcpp.jam, here {RAW_RULES[rule]}')
        # `case <pattern> :` is followed by a statement.
        if case_pattern and word == ':':
            statement, case_pattern = True, False
            continue
        case_pattern = case_pattern or (statement and word == 'case')
        statement = word in STATEMENT_STARTS


# The Doc Comment commands webcpp uses, each of which MrDocs renders. MrDocs drops @sa,
# @deprecated, @since, @todo and @retval without a word, and an @ that starts no command
# confuses its parser.
DOC_COMMANDS = {'brief', 'param', 'tparam', 'return', 'returns', 'throws', 'pre', 'post', 'note',
                'see', 'code', 'endcode', 'details', 'par', 'copydoc', 'ref'}

# The characters that clang's comment parser, which MrDocs uses, reads literally after a
# backslash: \@ is a literal @.
DOC_ESCAPES = set('\\@&$#<>%".:|-')

DOC_COMMAND_LIST = ', '.join(f'@{command}' for command in sorted(DOC_COMMANDS))

COMMAND = re.compile(r'[A-Za-z]+')

IDENTIFIER = re.compile(r'[A-Za-z0-9_]+')

NUMBER = re.compile(r"[A-Za-z0-9_.']+")

# What @ref or \ref takes for its argument, as clang's comment parser reads it: the word after
# the spaces that follow the command, up to the next space.
REF_ARGUMENT = re.compile(r'\s+(\S+)')

# A raw string literal's opening, up to its parenthesis: R"delimiter(.
RAW_STRING = re.compile(r'(?<![A-Za-z0-9_])(?:u8|[uUL])?R"([^()\\\s]{0,16})\(')

Character = tuple[str, int]

# A piece of C++ text, as cpp_tokens reads it: its kind, its text and the line it starts on.
Token = tuple[str, str, int]


def cpp_tokens(text: str) -> Iterator[Token]:
    """Each token of the C++ text that the rules read, with the line it starts on.

    The kinds are 'line-comment', its text after the //; 'block-comment', its text between /* and
    */ (to the end of the text when it is not closed); 'literal', a string or a character literal,
    raw or not; 'word', an identifier or a number, a number with its digit separators (1'000);
    and 'other', any other character. A comment marker inside a literal opens nothing, and a word
    inside a comment or a literal is no word."""
    position = 0
    line = 1
    while position < len(text):
        character = text[position]
        if character.isspace():
            line += character == '\n'
            position += 1
            continue
        if text.startswith('//', position):
            end = text.find('\n', position)
            end = len(text) if end < 0 else end
            yield 'line-comment', text[position + 2:end], line
            position = end
            continue
        if text.startswith('/*', position):
            end = text.find('*/', position + 2)
            end = len(text) if end < 0 else end
            yield 'block-comment', text[position + 2:end], line
            line += text.count('\n', position, end)
            position = end + 2
            continue
        start, start_line = position, line
        raw = RAW_STRING.match(text, position) if character in 'uULR' else None
        if raw:
            close = text.find(f'){raw.group(1)}"', raw.end())
            close = len(text) if close < 0 else close + len(raw.group(1)) + 2
            line += text.count('\n', position, close)
            position = close
            yield 'literal', text[start:position], start_line
            continue
        if character in '"\'':
            # The literal ends at its closing quote, or at a newline that no backslash splices:
            # the apostrophe of an #error opens one that never closes. The newline is left to
            # the loop, which counts it, as it counts a spliced one here.
            position += 1
            while position < len(text) and text[position] not in (character, '\n'):
                if text[position] == '\\':
                    line += text[position + 1:position + 2] == '\n'
                    position += 1
                position += 1
            if text[position:position + 1] == character:
                position += 1
            yield 'literal', text[start:position], start_line
            continue
        if character.isalnum() or character == '_':
            # A number may hold digit separators, which an identifier cannot.
            word = NUMBER if character.isdigit() else IDENTIFIER
            matched = word.match(text, position)
            position = matched.end() if matched else position + 1
            yield 'word', text[start:position], start_line
            continue
        position += 1
        yield 'other', character, start_line


def doc_comments_of(text: str) -> Iterator[list[Character]]:
    """Each Doc Comment of the C++ text as its characters, each with its line.

    A Doc Comment is a /** */ or /*! */ block, or a run of /// or //! comments on consecutive
    lines, which clang reads as one. A marker inside a string or a character literal, raw or not,
    opens nothing, and neither does a digit separator: 1'000."""
    run: list[Character] = []
    run_line = 0
    for kind, body, line in cpp_tokens(text):
        if kind == 'line-comment':
            if body[:1] in ('/', '!') and not body.startswith('//'):
                if run and line != run_line + 1:
                    yield run
                    run = []
                run.extend((part, line) for part in body[1:] + '\n')
                run_line = line
            elif run:
                yield run
                run = []
            continue
        if run:
            yield run
            run = []
        if kind == 'block-comment' and body[:1] in ('*', '!') and not body.startswith('**') \
                and body != '*':
            comment: list[Character] = []
            for part in body:
                comment.append((part, line))
                line += part == '\n'
            yield comment[1:]
    if run:
        yield run


def reference_faults(command: str, argument: str) -> Iterator[str]:
    """What is wrong with the argument of a reference, @ref or \\ref: a colon after it, which
    MrDocs drops from the page without a word."""
    if argument.endswith(':'):
        yield (f'{command} {argument} MrDocs drops the colon that follows a reference; reword the '
               'sentence so that no colon follows it')


def doc_comments(path: str, text: str) -> Iterator[Finding]:
    """Every command of a Doc Comment, @name or \\name, is one of DOC_COMMANDS, and an @ that
    starts no command is written \\@; no colon follows a reference, @ref or \\ref. What lies
    between @code and @endcode is verbatim."""
    if not path.endswith(('.hpp', '.cpp')):
        return
    for comment in doc_comments_of(text):
        characters = ''.join(character for character, _ in comment)
        verbatim = False
        index = 0
        while index < len(characters):
            character = characters[index]
            index += 1
            if character not in '@\\':
                continue
            if character == '\\' and characters[index:index + 1] in DOC_ESCAPES:
                index += 1
                continue
            line = comment[index - 1][1]
            name = COMMAND.match(characters, index)
            if name is None:
                if character == '@' and not verbatim:
                    yield (path, line, 'a bare @ in a Doc Comment; write \\@ for a literal one')
                continue
            command = name.group(0)
            index = name.end()
            if verbatim:
                verbatim = command != 'endcode'
            elif command == 'code':
                verbatim = True
            elif command == 'ref':
                argument = REF_ARGUMENT.match(characters, index)
                if argument is not None:
                    for message in reference_faults(f'{character}ref', argument.group(1)):
                        yield (path, line, message)
            elif command not in DOC_COMMANDS:
                yield (path, line, f'{character}{command} is not a Doc Comment command webcpp '
                       f'uses; write \\{character} for a literal {character}')


# A name between two pairs of underscores in a code span, __wasip2__ or __EMSCRIPTEN__, whose
# first pair no backslash escapes and no letter, digit or underscore touches from outside.
DUNDER = re.compile(r'(?<![\\\w])__\w(?:[^`]*?\w)?__(?!\w)')

# A command that opens or closes a verbatim block of a Doc Comment, @code or \code and their end.
VERBATIM_COMMAND = re.compile(r'[@\\](code|endcode)(?![A-Za-z])')


def code_spans(characters: str) -> Iterator[tuple[int, int]]:
    """The code spans of a Doc Comment's text, each as the index of its opening backtick and the
    index just past its closing one: a run of backticks up to the next run of as many, outside
    @code ... @endcode, which is verbatim."""
    verbatim = False
    index = 0
    while index < len(characters):
        command = VERBATIM_COMMAND.match(characters, index)
        if command is not None:
            verbatim = command.group(1) == 'code'
            index = command.end()
            continue
        if verbatim or characters[index] != '`':
            index += 1
            continue
        run = len(characters[index:]) - len(characters[index:].lstrip('`'))
        fence = '`' * run
        close = index + run
        while True:
            close = characters.find(fence, close)
            if close < 0 or characters[close + run:close + run + 1] != '`':
                break
            close += run + 1
        if close < 0:
            index += run
            continue
        yield index, close + run
        index = close + run


def doc_code_spans(path: str, text: str) -> Iterator[Finding]:
    """No code span of a Doc Comment holds a name between two pairs of underscores unescaped:
    MrDocs reads `__wasip2__` as Markdown's strong emphasis, even in code, and the page shows a
    bold wasip2. `\\__wasip2__` is shown as written."""
    if not path.endswith(('.hpp', '.cpp')):
        return
    for comment in doc_comments_of(text):
        characters = ''.join(character for character, _ in comment)
        for start, end in code_spans(characters):
            if DUNDER.search(characters, start, end) is not None:
                yield (path, comment[start][1],
                       f'{characters[start:end]} MrDocs reads __...__ in a code span as bold, and '
                       'shows the name without its underscores; write \\__ for the first pair')


# A library's public header: a C or C++ header under libs/<name>/include, or under the same
# directory of a fixture library, which the tests of the build place in libs/.
LIBRARY_HEADER = re.compile(r'(libs|tools/test/fixtures)/[^/]+/include/.+\.(hpp|hxx|hh|h|ipp|inl)')


# Emscripten's macros whose arguments end with JavaScript: the body of an EM_JS function, the code
# of an EM_ASM block. The tokens of C++ read it, and a throw there is JavaScript's.
JAVASCRIPT_MACROS = frozenset({
    'EM_JS', 'EM_ASYNC_JS', 'EM_ASM', 'EM_ASM_INT', 'EM_ASM_PTR', 'EM_ASM_DOUBLE',
    'MAIN_THREAD_EM_ASM', 'MAIN_THREAD_EM_ASM_INT', 'MAIN_THREAD_EM_ASM_PTR',
    'MAIN_THREAD_EM_ASM_DOUBLE', 'MAIN_THREAD_ASYNC_EM_ASM',
    # Deprecated spellings, still defined by em_asm.h.
    'EM_ASM_', 'EM_ASM_ARGS', 'EM_ASM_INT_V', 'EM_ASM_DOUBLE_V',
})


def outside_javascript(tokens: list[Token]) -> list[Token]:
    """The tokens, but those of each call of a macro of JAVASCRIPT_MACROS, from its name to the
    parenthesis that closes it."""
    kept: list[Token] = []
    index = 0
    while index < len(tokens):
        kind, word, _ = tokens[index]
        opens = tokens[index + 1:index + 2] and tokens[index + 1][1] == '('
        if kind != 'word' or word not in JAVASCRIPT_MACROS or not opens:
            kept.append(tokens[index])
            index += 1
            continue
        depth = 0
        index += 1
        while index < len(tokens):
            if tokens[index][0] == 'other':
                depth += {'(': 1, ')': -1}.get(tokens[index][1], 0)
            index += 1
            if depth == 0:
                break
    return kept


def bare_throw(path: str, text: str) -> Iterator[Finding]:
    """A library's public header holds no throw expression, outside its comments and its
    literals: an exception is raised through boost::throw_exception, which a build without
    exceptions turns into a call of the program's handler. A throw inside a region that only a
    build with exceptions compiles is refused too, and so is a rethrow, throw;, which
    std::rethrow_exception replaces. The words noexcept, throws and throw_exception are other
    words. Unlike the build without exceptions that clang-tidy analyses, this reads a template
    that nothing instantiates. The JavaScript of an EM_JS function or an EM_ASM block is not
    read: a throw there is JavaScript's."""
    if not LIBRARY_HEADER.fullmatch(path):
        return
    tokens = outside_javascript(
        [token for token in cpp_tokens(text) if not token[0].endswith('-comment')])
    for index, (kind, word, line) in enumerate(tokens):
        if kind != 'word' or word != 'throw':
            continue
        if tokens[index + 1:index + 2] and tokens[index + 1][1] == ';':
            yield (path, line, 'a bare throw; in a library header; rethrow with '
                   'std::rethrow_exception(std::current_exception()), or not at all')
        else:
            yield (path, line, 'a bare throw in a library header; raise the exception with '
                   'boost::throw_exception, which a build without exceptions turns into a call '
                   'of the program\'s handler')


LINE_LIMIT = 100


def line_length(path: str, text: str) -> Iterator[Finding]:
    """No line of a Python file is longer than LINE_LIMIT columns."""
    if not path.endswith('.py'):
        return
    for number, line in enumerate(text.splitlines(), 1):
        if len(line) > LINE_LIMIT:
            yield (path, number, f'{len(line)} columns, over the limit of {LINE_LIMIT}')


def blank_lines(path: str, text: str) -> Iterator[Finding]:
    """Two blank lines come before each top-level def or class of a Python file, counted from its
    first decorator, or from the comment lines just above it, unless nothing comes before it. A
    file Python cannot parse is left to Pyright."""
    if not path.endswith('.py'):
        return
    try:
        module = ast.parse(text)
    except (SyntaxError, ValueError):
        return
    lines = text.splitlines()
    for node in module.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        # 0-based, the first line of the block: its first decorator, then its comments.
        first = min([node.lineno, *(decorator.lineno for decorator in node.decorator_list)]) - 1
        while first > 0 and lines[first - 1].startswith('#'):
            first -= 1
        blank = 0
        while first - blank > 0 and not lines[first - blank - 1].strip():
            blank += 1
        if first - blank > 0 and blank != 2:
            yield (path, first + 1, f'{blank} blank line{"" if blank == 1 else "s"} before a '
                   'top-level def or class, where 2 are')


JAM_COMMENT_LIMIT = 80


def jam_comments(path: str, text: str) -> Iterator[Finding]:
    """No comment line of a Jam file is longer than JAM_COMMENT_LIMIT columns."""
    name = PurePosixPath(path).name
    if not (name.endswith('.jam') or name in ('Jamroot', 'Jamfile')):
        return
    for number, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith('#') and len(line) > JAM_COMMENT_LIMIT:
            yield (path, number, f'{len(line)} columns, over the limit of {JAM_COMMENT_LIMIT} '
                   'for a comment')


C_FAMILY = ('.cpp', '.hpp', '.ipp', '.h', '.c')

# The digits of an octal escape, each of which an empty slice is not.
OCTAL = tuple('01234567')


def octal_escapes(path: str, text: str) -> Iterator[Finding]:
    """No octal escape of a string or character literal runs into a decimal digit: C++ reads
    "\\2200" as "\\220" and "0", and MSVC's warning C4125, an error under /WX, refuses it. A raw
    literal holds no escape."""
    if not path.endswith(C_FAMILY):
        return
    for kind, token, line in cpp_tokens(text):
        if kind != 'literal' or RAW_STRING.match(token):
            continue
        position = 0
        while position < len(token):
            if token[position] != '\\':
                position += 1
                continue
            digits = 0
            while digits < 3 and token[position + 1 + digits:position + 2 + digits] in OCTAL:
                digits += 1
            if digits == 0:
                position += 2
                continue
            following = token[position + 1 + digits:position + 2 + digits]
            if following.isdigit():
                yield (path, line, f'an octal escape runs into the digit {following}; write the '
                       'digit as an escape too, or end the literal there')
            position += 1 + digits


# The comments clang-format obeys, as its isClangFormatOff and isClangFormatOn read them: a line
# comment exactly // clang-format off, or followed by a colon and a reason, and a block comment
# exactly /* clang-format off */, the same for on. clang-format formats behind any other spelling.
LINE_FORMAT_SWITCH = re.compile(r' clang-format (off|on)(:.*)?')
BLOCK_FORMAT_SWITCH = re.compile(r' clang-format (off|on) ')


def format_switch(kind: str, text: str) -> str | None:
    """'off' or 'on' where the comment of `kind` and `text` (a token of cpp_tokens) is one
    clang-format obeys, else None."""
    if kind == 'line-comment':
        switch = LINE_FORMAT_SWITCH.fullmatch(text.rstrip('\r\n'))
    else:
        switch = BLOCK_FORMAT_SWITCH.fullmatch(text)
    return switch.group(1) if switch else None


def javascript_unformatted(path: str, text: str) -> Iterator[Finding]:
    """Each call of a macro of JAVASCRIPT_MACROS lies between a // clang-format off and a
    // clang-format on: clang-format reads the JavaScript as C++ and breaks it, () => into
    () = >, === into == =, a template literal across lines, a regular expression /w+/ into
    / w + /, which still parses and means another thing."""
    if not path.endswith(C_FAMILY):
        return
    tokens = list(cpp_tokens(text))
    formatted = True
    for index, (kind, word, line) in enumerate(tokens):
        if kind.endswith('-comment'):
            switch = format_switch(kind, word)
            if switch:
                formatted = switch == 'on'
            continue
        opens = tokens[index + 1:index + 2] and tokens[index + 1][1] == '('
        if formatted and kind == 'word' and word in JAVASCRIPT_MACROS and opens:
            yield (path, line, f'{word} outside a // clang-format off region; clang-format '
                   'reads its JavaScript as C++ and breaks it (() => becomes () = >)')


def native_exists(path: str, text: str) -> Iterator[Finding]:
    """Every path.exists of a Jam file is given [ path.native ... ]: b2's builtin asks the system
    about the path as it is written, and b2's own form of a Windows path, /D:/a/..., names no
    file there. A path already native passes through path.native unchanged."""
    name = PurePosixPath(path).name
    if not (name.endswith('.jam') or name in ('Jamroot', 'Jamfile')):
        return
    tokens = list(jam_tokens(text))
    for index, (word, line) in enumerate(tokens):
        if word != 'path.exists':
            continue
        following = [token for token, _ in tokens[index + 1:index + 3]]
        if following != ['[', 'path.native']:
            yield (path, line, 'path.exists is given a path in b2\'s form, which names no file on '
                   'Windows; give it [ path.native ... ]')


# The config a library's meta/include-boundaries.json may hold, and what each of its boundaries
# may hold. "except" is the only optional key of a boundary.
CONFIG_KEYS = {'boundaries'}
BOUNDARY_KEYS = {'headers', 'except', 'must-not-include', 'why'}
REQUIRED_BOUNDARY_KEYS = BOUNDARY_KEYS - {'except'}

# libs/<name>/meta/include-boundaries.json.
BOUNDARIES_CONFIG = re.compile(r'libs/([^/]+)/meta/include-boundaries\.json')

# An #include line, its argument the text between <> or "", whichever delimits it.
INCLUDE = re.compile(r'^\s*#\s*include\s*[<"]([^>"]*)[>"]')


def glob_matches(paths: list[PurePosixPath], pattern: str) -> list[PurePosixPath]:
    """The paths, relative to the library, that pattern matches: anchored at both ends, as many
    segments as pattern has, each matched against pattern's with fnmatch.fnmatchcase, so * stays
    within one path segment and never reaches a deeper one. pathlib's own PurePath.match is
    right-anchored instead, so a pattern of n segments also matches a path of more than n whose
    last n agree with it; this does not."""
    pattern_parts = PurePosixPath(pattern).parts
    return [path for path in paths
           if len(path.parts) == len(pattern_parts)
           and all(fnmatch.fnmatchcase(part, pattern_part)
                   for part, pattern_part in zip(path.parts, pattern_parts))]


def boundary_findings(config_path: str, boundary: object, library_paths: list[PurePosixPath],
                      prefix: str) -> Iterator[Finding]:
    """What is wrong with one boundary of config_path's "boundaries": an unknown or a missing
    key, a glob that matches no file of the library, or a header it covers, less its except,
    that includes a path starting with one of its must-not-include prefixes."""
    if not isinstance(boundary, dict):
        yield (config_path, 1, 'each boundary must be an object')
        return
    unknown = sorted(set(boundary) - BOUNDARY_KEYS)
    if unknown:
        yield (config_path, 1, f'a boundary names the key {unknown[0]!r}, which is none of '
               f'{sorted(BOUNDARY_KEYS)}')
        return
    missing = sorted(REQUIRED_BOUNDARY_KEYS - set(boundary))
    if missing:
        yield (config_path, 1, f'a boundary is missing {missing[0]!r}')
        return
    headers, excepted = boundary['headers'], boundary.get('except', [])
    must_not_include, why = boundary['must-not-include'], boundary['why']
    lists = (headers, excepted, must_not_include)
    malformed = (any(not isinstance(value, list) for value in lists)
                or any(not isinstance(item, str) for value in lists for item in value)
                or not isinstance(why, str) or not why)
    if malformed:
        yield (config_path, 1, '"headers", "except" and "must-not-include" must be lists of '
               'strings, and "why" a non-empty string')
        return
    covered: set[PurePosixPath] = set()
    for name, patterns in (('headers', headers), ('except', excepted)):
        for pattern in patterns:
            matches = glob_matches(library_paths, pattern)
            if not matches:
                yield (config_path, 1, f'the {name} glob {pattern!r} matches no file of {prefix}')
            elif name == 'headers':
                covered.update(matches)
    excluded = {path for pattern in excepted for path in glob_matches(library_paths, pattern)}
    for relative in sorted(covered - excluded, key=str):
        yield from header_findings(prefix + str(relative), must_not_include, why)


def header_findings(path: str, must_not_include: list[str], why: str) -> Iterator[Finding]:
    """A line of the header at path that #includes a path starting with one of must_not_include,
    reported with why."""
    with open(path, encoding='utf-8', errors='replace') as file:
        lines = file.read().splitlines()
    for number, line in enumerate(lines, 1):
        included = INCLUDE.match(line)
        if included and any(included.group(1).startswith(forbidden)
                            for forbidden in must_not_include):
            yield (path, number, why)


def library_findings(config_path: str, all_paths: list[str]) -> Iterator[Finding]:
    """What is wrong with one library's meta/include-boundaries.json, at config_path."""
    with open(config_path, encoding='utf-8', errors='replace') as file:
        text = file.read()
    try:
        document = json.loads(text)
    except json.JSONDecodeError as error:
        yield (config_path, 1, f'not valid JSON: {error}')
        return
    if not isinstance(document, dict) or set(document) != CONFIG_KEYS:
        yield (config_path, 1, f'the file must hold exactly one key, {sorted(CONFIG_KEYS)[0]!r}')
        return
    boundaries = document['boundaries']
    if not isinstance(boundaries, list):
        yield (config_path, 1, '"boundaries" must be a list')
        return
    prefix = config_path[:-len('meta/include-boundaries.json')]
    library_paths = sorted(PurePosixPath(path[len(prefix):]) for path in all_paths
                           if path.startswith(prefix) and path != config_path)
    for boundary in boundaries:
        yield from boundary_findings(config_path, boundary, library_paths, prefix)


def include_boundaries(paths: list[str]) -> Iterator[Finding]:
    """Each library of libs/ that declares its own meta/include-boundaries.json is held to it:
    every header its boundaries' headers glob matches, less its except, is read for its
    #include <...> and #include "..." lines; one that names a path starting with one of the
    boundary's must-not-include prefixes fails at its line, with the boundary's why. A library
    without the file passes silently. A malformed file, an unknown key, or a glob that matches
    no file of the library fails, naming the file."""
    for config_path in sorted(paths):
        if BOUNDARIES_CONFIG.fullmatch(config_path):
            yield from library_findings(config_path, paths)


LINT_CONFIG = re.compile(r'libs/([^/]+)/meta/lint\.json')

# The keys of a library's meta/lint.json, each the reason the library gives for its rule.
LINT_CONFIG_KEYS = frozenset({'nodiscard-results'})


# The keys of a class head: what opens a class's scope, whose members are declarations.
CLASS_KEYS = frozenset({'class', 'struct', 'union'})

# The words of a class head between its key and its name.
CLASS_ATTRIBUTES = frozenset({'alignas', '__declspec', '__attribute__'})

# The words that may stand between a function's parameter list and its trailing return type.
FUNCTION_QUALIFIERS = frozenset({'const', 'volatile', 'noexcept', 'throw'})

# A word that is no function's name, though a parenthesis follows it.
NOT_A_NAME = frozenset({'operator', 'decltype', 'noexcept', 'alignas', 'requires', 'sizeof',
                        'static_assert', 'throw'})


def declaration_tokens(text: str) -> list[Token]:
    """The tokens of the C++ text that the rule nodiscard-results reads: neither a comment nor
    any token of a preprocessor directive, whose braces and parentheses open nothing, its lines
    continued with a backslash too."""
    tokens = [token for token in cpp_tokens(text) if not token[0].endswith('-comment')]
    lines = text.splitlines()
    first_of_line: dict[int, str] = {}
    for _, token, line in tokens:
        first_of_line.setdefault(line, token)
    directive: set[int] = set()
    for line, token in first_of_line.items():
        if token == '#':
            while True:
                directive.add(line)
                if line > len(lines) or not lines[line - 1].endswith('\\'):
                    break
                line += 1
    return [token for token in tokens if token[2] not in directive]


def closing_angle(tokens: list[Token], opening: int) -> int | None:
    """The index of the > that closes the < at opening: < and > inside parentheses, and the > of
    an ->, count for nothing, so that >> closes two. None when a ;, { or } comes first."""
    depth = parentheses = 0
    for index in range(opening, len(tokens)):
        token = tokens[index][1]
        if token in (';', '{', '}'):
            return None
        if token == '(':
            parentheses += 1
        elif token == ')':
            parentheses -= 1
        elif parentheses == 0 and token == '<':
            depth += 1
        elif parentheses == 0 and token == '>' and tokens[index - 1][1] != '-':
            depth -= 1
            if depth == 0:
                return index
    return None


def is_scope(tokens: list[Token], index: int) -> bool:
    """Whether the tokens at index are ::, a scope resolution."""
    return (index + 1 < len(tokens) and tokens[index][1] == ':' and tokens[index + 1][1] == ':')


def after_name(tokens: list[Token], index: int) -> tuple[int, bool, int]:
    """Past the name that starts at index, qualified or not, each of its parts a word with its
    template arguments, if any: the index after it, whether it was qualified, and the index of
    its last word."""
    position, qualified, last = index, False, index
    while position < len(tokens) and tokens[position][0] == 'word':
        last = position
        position += 1
        if position < len(tokens) and tokens[position][1] == '<':
            close = closing_angle(tokens, position)
            if close is None:
                break
            position = close + 1
        if not (is_scope(tokens, position) and position + 2 < len(tokens)
                and tokens[position + 2][0] == 'word'):
            break
        position += 2
        qualified = True
    return position, qualified, last


def is_class_head(head: list[Token]) -> bool:
    """Whether head, the tokens before a {, is a class's: its last class, struct or union outside
    angle brackets and parentheses, not an enum's, then its attributes, alignas(...) and export
    macros, BOOST_SYMBOL_VISIBLE or WEBCPP_X_DECL(...), its name, final, and nothing but its base
    clause before the {. A function that returns struct x * is not one, nor a variable
    struct x y {...}."""
    key = None
    angles = parentheses = 0
    for index, (_, token, _) in enumerate(head):
        if token == '(':
            parentheses += 1
        elif token == ')':
            parentheses -= 1
        elif token == '<' and parentheses == 0:
            angles += 1
        elif token == '>' and parentheses == 0 and angles > 0:
            angles -= 1
        elif (token in CLASS_KEYS and angles == 0 and parentheses == 0
              and (index == 0 or head[index - 1][1] != 'enum')):
            key = index
    if key is None:
        return False
    position = key + 1
    while position < len(head):
        token = head[position][1]
        if token == '[' and position + 1 < len(head) and head[position + 1][1] == '[':
            while position < len(head) and not (head[position][1] == ']'
                                                and head[position - 1][1] == ']'):
                position += 1
            position += 1
        elif (head[position][0] == 'word' and position + 1 < len(head)
              and head[position + 1][0] == 'word' and head[position + 1][1] != 'final'):
            position += 1
        elif ((token in CLASS_ATTRIBUTES or token.isupper()) and position + 1 < len(head)
              and head[position + 1][1] == '('):
            depth = 0
            position += 1
            while position < len(head):
                depth += {'(': 1, ')': -1}.get(head[position][1], 0)
                position += 1
                if depth == 0:
                    break
        else:
            break
    position, _, _ = after_name(head, position)
    if position < len(head) and head[position][1] == 'final':
        position += 1
    # The name took any :: that qualifies it: a colon after it opens the base clause, whose first
    # base may be ::qualified.
    return position == len(head) or head[position][1] == ':'


def opens_declarations(tokens: list[Token], brace: int) -> bool:
    """Whether the { at brace opens a scope whose statements are declarations: a namespace's, a
    class's, a struct's, a union's, or an extern "C" block. A function's body, a lambda's, an
    initializer, an enum and a requires expression do not."""
    start = brace
    while start > 0 and tokens[start - 1][1] not in (';', '{', '}'):
        start -= 1
    head = tokens[start:brace]
    if any(token == 'namespace' for _, token, _ in head):
        return True
    if len(head) >= 2 and head[-2][1] == 'extern' and head[-1][0] == 'literal':
        return True
    return is_class_head(head)


def declaration_level(tokens: list[Token]) -> list[bool]:
    """For each token, whether it stands where a namespace, a class or an extern "C" block
    declares its members: inside no function body, lambda, initializer or enum, at any depth, and
    inside no parenthesis opened in its scope, where a parameter is."""
    level: list[bool] = []
    scopes = [(True, 0)]
    parentheses = 0
    for index, (_, token, _) in enumerate(tokens):
        declares, base = scopes[-1]
        level.append(declares and parentheses == base)
        if token == '{':
            scopes.append((declares and parentheses == base and opens_declarations(tokens, index),
                           parentheses))
        elif token == '}' and len(scopes) > 1:
            scopes.pop()
        elif token == '(':
            parentheses += 1
        elif token == ')':
            parentheses -= 1
    return level


def result_type(tokens: list[Token], index: int, aliases: dict[str, bool]) -> int | None:
    """When the word at index names a boost::system::result: the index of the type's last token.
    It is system::result<...>, qualified further or not, or the name of an alias of a result,
    with its template arguments when the alias is a template's. None otherwise."""
    kind, word, _ = tokens[index]
    if kind != 'word' or index > 0 and tokens[index - 1][1] == '.':
        return None
    templated = aliases.get(word)
    named = (word == 'result' and index >= 3 and is_scope(tokens, index - 2)
             and tokens[index - 3][1] == 'system')
    if named:
        templated = True
    if templated is None:
        return None
    if not templated:
        return index
    if index + 1 < len(tokens) and tokens[index + 1][1] == '<':
        return closing_angle(tokens, index + 1)
    return None


def type_start(tokens: list[Token], index: int) -> int:
    """The index of the first token of the qualified name whose last word is at index."""
    start = index
    while start >= 2 and is_scope(tokens, start - 2):
        start -= 2
        if start >= 1 and tokens[start - 1][0] == 'word':
            start -= 1
    return start


def past_typename(tokens: list[Token], index: int) -> int:
    """The index of the first word of the type that starts at index, past typename and a leading
    ::."""
    while index < len(tokens) and tokens[index][1] in ('typename', ':'):
        index += 1
    return index


def result_aliases(tokens: list[Token]) -> dict[str, bool]:
    """The names that the tokens give boost::system::result, each with whether it takes template
    arguments: an alias declaration's, using name = ...;, or a typedef's whose type is a result,
    an alias of such an alias too; and result itself after using boost::system::result; or using
    namespace boost::system;."""
    aliases: dict[str, bool] = {}
    while True:
        found = dict(aliases)
        for index, (_, word, _) in enumerate(tokens[:-2]):
            following = tokens[index + 1][1]
            if word == 'using' and following != 'namespace' and tokens[index + 2][1] == '=':
                position, _, last = after_name(tokens, past_typename(tokens, index + 3))
                if (result_type(tokens, last, found) == position - 1 and position < len(tokens)
                        and tokens[position][1] == ';'):
                    found[following] = index > 0 and tokens[index - 1][1] == '>'
            elif word == 'using':
                namespace = following == 'namespace'
                position, _, _ = after_name(tokens, past_typename(tokens, index + 1 + namespace))
                named = [token for _, token, _ in tokens[index + 1:position]]
                wanted = ['system'] if namespace else ['system', ':', ':', 'result']
                if (position < len(tokens) and tokens[position][1] == ';'
                        and named[-len(wanted):] == wanted):
                    found['result'] = True
            elif word == 'typedef':
                position, _, last = after_name(tokens, past_typename(tokens, index + 1))
                if (result_type(tokens, last, found) == position - 1 and position + 1 < len(tokens)
                        and tokens[position][0] == 'word' and tokens[position + 1][1] == ';'):
                    found[tokens[position][1]] = False
        if found == aliases:
            return aliases
        aliases = found


def declaration_words(tokens: list[Token], before: int) -> set[str]:
    """The tokens of the declaration that ends at before, back to the ;, { or } before it, or to
    an access specifier's colon."""
    words: set[str] = set()
    while before >= 0:
        token = tokens[before][1]
        if token in (';', '{', '}'):
            break
        if token == ':' and not is_scope(tokens, before) and not (
                before > 0 and is_scope(tokens, before - 1)):
            break
        words.add(token)
        before -= 1
    return words


def has_body(tokens: list[Token], parameters: int) -> bool:
    """Whether the function whose parameter list opens at parameters is defined there: a { comes
    after the list, its qualifiers and its trailing return type, before a ;."""
    depth = 0
    for index in range(parameters, len(tokens)):
        token = tokens[index][1]
        depth += {'(': 1, ')': -1}.get(token, 0)
        if depth == 0 and token in (';', '{', '}'):
            return token == '{'
    return False


def trailing_name(tokens: list[Token], arrow: int) -> int | None:
    """The index of the name of the function whose trailing return type follows the -> whose -
    is at arrow, back over its qualifiers and noexcept(...) to its parameter list. None when no
    plain name comes before the list: a lambda's, an operator's or a qualified name's."""
    position = arrow - 1
    while position >= 0:
        token = tokens[position][1]
        if token in FUNCTION_QUALIFIERS or token == '&':
            position -= 1
            continue
        if token != ')':
            return None
        depth = 0
        while position >= 0:
            depth += {')': 1, '(': -1}.get(tokens[position][1], 0)
            if depth == 0:
                break
            position -= 1
        name = position - 1
        if name >= 0 and tokens[name][1] in ('noexcept', 'throw'):
            position = name - 1
            continue
        if (name < 0 or tokens[name][0] != 'word' or tokens[name][1] in NOT_A_NAME
                or (name >= 2 and is_scope(tokens, name - 2))):
            return None
        return name
    return None


def results_without_nodiscard(path: str, text: str,
                              aliases: dict[str, bool] | None = None) -> Iterator[int]:
    """The line of the name of each function a C++ header declares returning a
    boost::system::result, before its name or after it as a trailing return type, with no
    [[nodiscard]] among the words of its declaration: back to the ;, { or } before it, or to an
    access specifier's colon. The result is system::result<...>, or an alias of it: one of
    aliases, else one the header declares. Only a namespace's, a class's and an extern "C"
    block's declarations are read: a variable written T name(arguments); inside a function's body
    is no declaration of a function. A qualified name, holder::member(...) or ns::function(...),
    redeclares what its first declaration answers for, and is not read; nor is a friend
    declaration without a body, which takes no attribute, an operator, a lambda or an explicit
    specialization, f<int>(...). A result that is a variable's type, a
    cast's or a constructor call's has no name and a parenthesis after it."""
    tokens = declaration_tokens(text)
    if aliases is None:
        aliases = result_aliases(tokens)
    level = declaration_level(tokens)
    for index in range(len(tokens)):
        if not level[index]:
            continue
        end = result_type(tokens, index, aliases)
        if end is None:
            continue
        start = type_start(tokens, index)
        if start >= 2 and tokens[start - 1][1] == '>' and tokens[start - 2][1] == '-':
            trailing = trailing_name(tokens, start - 2)
            if trailing is None:
                continue
            name, declaration = trailing, trailing
        else:
            name = end + 1
            after, qualified, _ = after_name(tokens, name)
            if (qualified or after != name + 1 or after >= len(tokens)
                    or tokens[name][1] in NOT_A_NAME or tokens[after][1] != '('):
                continue
            # The walk back reads the type's own qualifiers too, and stops at none of them: a
            # leading :: may follow a word that is no qualifier, friend ::boost::...
            declaration = index
        words = declaration_words(tokens, declaration - 1)
        # A friend declaration without a body takes no attribute (clang refuses one, GCC
        # ignores it): the function's first declaration answers for it. A friend defined in the
        # class is its first declaration, and is read.
        if 'friend' in words and not has_body(tokens, name + 1):
            continue
        if 'nodiscard' not in words:
            yield tokens[name][2]


def nodiscard_results(paths: list[str]) -> Iterator[Finding]:
    """Each library of libs/ whose meta/lint.json holds "nodiscard-results", its reason, is held
    to it: a function of its include/ headers that returns boost::system::result, or an alias of
    it any of them declares, and is not [[nodiscard]] fails at its line, with the reason. A
    malformed file, or an unknown key, fails naming the file. A library without the file, or
    without the key, passes silently."""
    for config_path in sorted(paths):
        if not LINT_CONFIG.fullmatch(config_path):
            continue
        with open(config_path, encoding='utf-8', errors='replace') as file:
            text = file.read()
        try:
            document = json.loads(text)
        except json.JSONDecodeError as error:
            yield (config_path, 1, f'not valid JSON: {error}')
            continue
        if not isinstance(document, dict) or not set(document) <= LINT_CONFIG_KEYS or any(
                not isinstance(value, str) or not value for value in document.values()):
            yield (config_path, 1, f'the file holds only the keys {sorted(LINT_CONFIG_KEYS)}, '
                   'each with a non-empty string, its reason')
            continue
        why = document.get('nodiscard-results')
        if why is None:
            continue
        prefix = config_path[:-len('meta/lint.json')] + 'include/'
        headers: dict[str, str] = {}
        for path in sorted(paths):
            if path.startswith(prefix) and LIBRARY_HEADER.fullmatch(path):
                with open(path, encoding='utf-8', errors='replace') as file:
                    headers[path] = file.read()
        # An alias one header declares names a result in every header of the library.
        aliases = result_aliases([token for header in headers.values()
                                  for token in declaration_tokens(header)])
        for path, header in headers.items():
            for line in results_without_nodiscard(path, header, aliases):
                    yield (path, line, f'a function returning boost::system::result without '
                           f'[[nodiscard]]: {why}')


def changelog_lines(path: str, text: str) -> Iterator[Finding]:
    """A library's changelog and a version's release notes keep AGENTS.md chapter 5's form, each
    line of them a bullet in it (tools/release/changelog.py)."""
    import changelog

    for line, message in changelog.file_findings(path, text):
        yield path, line, message


# Rules that look at one file at a time, each path read and handed to the rule with its text.
PER_FILE_RULES: dict[str, Callable[[str, str], Iterator[Finding]]] = {
    'licence': licence,
    'raw-rules': raw_rules,
    'doc-comments': doc_comments,
    'doc-code-spans': doc_code_spans,
    'bare-throw': bare_throw,
    'line-length': line_length,
    'blank-lines': blank_lines,
    'jam-comments': jam_comments,
    'native-exists': native_exists,
    'octal-escapes': octal_escapes,
    'javascript-unformatted': javascript_unformatted,
    'changelog': changelog_lines,
}

# Rules that need every path at once, to find a library's own files from among them.
WHOLE_TREE_RULES: dict[str, Callable[[list[str]], Iterator[Finding]]] = {
    'include-boundaries': include_boundaries,
    'nodiscard-results': nodiscard_results,
}

RULES = sorted({*PER_FILE_RULES, *WHOLE_TREE_RULES})

# What a rule prints once after its findings.
NOTES = {
    'doc-comments': f'The Doc Comment commands webcpp uses are {DOC_COMMAND_LIST}.',
}


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or arguments[0] not in RULES:
        print(f'usage: rules.py {"|".join(RULES)} < paths', file=sys.stderr)
        return 2
    name = arguments[0]
    paths = [path for path in sys.stdin.buffer.read().decode().split('\0') if path]
    findings: Iterator[Finding]
    if name in WHOLE_TREE_RULES:
        findings = WHOLE_TREE_RULES[name](paths)
    else:
        per_file = PER_FILE_RULES[name]

        def over_every_file() -> Iterator[Finding]:
            for path in paths:
                with open(path, encoding='utf-8', errors='replace') as file:
                    text = file.read()
                yield from per_file(path, text)

        findings = over_every_file()
    found = False
    for where, line, message in findings:
        print(f'{where}:{line}: {message}')
        found = True
    if found and name in NOTES:
        print(NOTES[name])
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
