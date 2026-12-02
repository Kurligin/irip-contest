<?php
// Demo stand only: lecture materials in the topic sections of course ASD-3, so that the tree of
// «Задача по материалам курса» is not empty. Our own short texts: a PDF lecture, a DOCX lecture,
// a folder with a PDF and a page. Files are made here (TCPDF from Moodle, DOCX by ZipArchive).
// Idempotent: an activity is found by its name and left as is. Nothing is deleted.
// Run after asd_course.php, inside the Moodle container:
//   docker compose exec -T moodle php < moodle/asd_materials.php

define('CLI_SCRIPT', true);
require '/var/www/html/config.php';
require_once($CFG->dirroot . '/course/lib.php');
require_once($CFG->dirroot . '/course/modlib.php');
require_once($CFG->libdir . '/resourcelib.php');
require_once($CFG->libdir . '/pdflib.php');

const SHORTNAME = 'ASD-3';

\core\session\manager::set_user(get_admin());

// --- texts: [title, [[heading, paragraph], ...]] ------------------------------------------------

$graphs = ['Лекция 1. Графы и их обходы', [
    ['Как хранить граф', 'Граф из n вершин и m рёбер хранят матрицей смежности (n×n, память O(n²), '
        . 'проверка ребра за O(1)) или списками смежности (память O(n + m), перебор соседей за их число). '
        . 'Для разреженных графов, где m много меньше n², выбирают списки смежности. Список рёбер удобен, '
        . 'когда рёбра нужно сортировать, например в алгоритме Крускала.'],
    ['Обход в ширину (BFS)', 'Заводим очередь и массив расстояний dist, заполненный значением -1. '
        . 'Кладём стартовую вершину s, dist[s] = 0. Пока очередь не пуста, достаём вершину v и для каждого '
        . 'соседа u с dist[u] = -1 ставим dist[u] = dist[v] + 1 и кладём u в очередь. Каждая вершина '
        . 'попадает в очередь один раз, поэтому время O(n + m). В невзвешенном графе dist[u] — длина '
        . 'кратчайшего пути от s до u в рёбрах. Чтобы восстановить путь, запоминаем родителя parent[u] = v.'],
    ['Обход в глубину (DFS)', 'Рекурсивно идём в первого непосещённого соседа, затем возвращаемся. '
        . 'Цвета вершин: белая — не посещена, серая — в стеке рекурсии, чёрная — обработана. Ребро в серую '
        . 'вершину в ориентированном графе означает цикл. Порядок выхода из вершин, развёрнутый задом '
        . 'наперёд, даёт топологическую сортировку ациклического графа. Глубокая рекурсия на Python '
        . 'упирается в лимит стека: для n до 10^5 нужен явный стек.'],
    ['Компоненты связности', 'Запускаем обход из каждой ещё не посещённой вершины и помечаем все '
        . 'достигнутые вершины номером текущей компоненты. Число запусков равно числу компонент. '
        . 'Время по-прежнему O(n + m).'],
]];

$paths = ['Лекция 2. Кратчайшие пути во взвешенном графе', [
    ['Постановка', 'Дан ориентированный граф с весами рёбер и стартовая вершина s. Нужно найти '
        . 'длины кратчайших путей от s до всех вершин. Если вершина недостижима, расстояние считают '
        . 'бесконечным, а в ответе обычно выводят -1.'],
    ['Релаксация', 'Ребро (v, u) с весом w релаксируется так: если dist[v] + w < dist[u], то '
        . 'dist[u] = dist[v] + w. Все алгоритмы этой лекции — разные порядки релаксаций.'],
    ['Алгоритм Дейкстры', 'Работает только при неотрицательных весах. Храним кучу пар (dist, вершина). '
        . 'Достаём пару с наименьшим расстоянием; если оно больше записанного dist, пара устарела и '
        . 'пропускается. Иначе расстояние до вершины окончательно, релаксируем её исходящие рёбра и кладём '
        . 'в кучу улучшенные пары. С двоичной кучей время O((n + m) log n), на Python это модуль heapq. '
        . 'Отрицательное ребро ломает алгоритм: окончательная вершина может улучшиться позже.'],
    ['Алгоритм Беллмана — Форда', 'n - 1 раз релаксируем все рёбра, время O(n·m). Допускает '
        . 'отрицательные веса. Если на n-й итерации какое-то расстояние ещё уменьшилось, из s достижим '
        . 'цикл отрицательного веса.'],
    ['Пути между всеми парами', 'Алгоритм Флойда — Уоршелла: для каждой промежуточной вершины k '
        . 'обновляем d[i][j] = min(d[i][j], d[i][k] + d[k][j]). Время O(n³), подходит для n до 400–500.'],
]];

$mst = ['Остовные деревья — тезисы', [
    ['Минимальный остов', 'Остов связного неориентированного графа — дерево из n - 1 рёбер, '
        . 'соединяющее все вершины. Минимальный остов имеет наименьшую сумму весов. Лемма о разрезе: '
        . 'самое лёгкое ребро любого разреза входит в некоторый минимальный остов.'],
    ['Алгоритм Крускала', 'Сортируем рёбра по весу и идём по ним; ребро берём, если его концы в разных '
        . 'компонентах. Компоненты хранит система непересекающихся множеств (DSU) с эвристиками сжатия '
        . 'путей и объединения по рангу. Время O(m log m) на сортировку.'],
    ['Алгоритм Прима', 'Растим дерево от одной вершины: куча хранит рёбра из дерева наружу, каждый раз '
        . 'добавляем самое лёгкое ребро в новую вершину. С кучей O(m log n), на плотном графе с массивом '
        . 'минимумов O(n²).'],
    ['Система непересекающихся множеств', 'Операции find(x) — представитель множества и union(a, b) — '
        . 'объединение. С обеими эвристиками амортизированное время операции почти константа (обратная '
        . 'функция Аккермана).'],
]];

$practice_page = ['Разбор задач. Дейкстра с кучей', '<p>Типичная задача практики: граф до 10<sup>5</sup> '
    . 'вершин и 2·10<sup>5</sup> рёбер, веса до 10<sup>9</sup>, вывести расстояния от вершины 1 или -1.</p>'
    . '<ol><li>Читать ввод целиком через <code>sys.stdin.buffer</code>: построчное чтение на 10<sup>5</sup> '
    . 'строк заметно медленнее.</li><li>Сумма весов достигает 10<sup>14</sup>: в C++ нужен '
    . '<code>long long</code>, «бесконечность» — 4·10<sup>18</sup>.</li><li>Устаревшие пары в куче '
    . 'пропускать сравнением с dist, а не удалять.</li><li>Матрица смежности на 10<sup>5</sup> вершин '
    . 'не помещается в память — только списки смежности.</li></ol>'
    . '<p>Частая ошибка: пометить вершину посещённой при добавлении в кучу, а не при извлечении. Тогда '
    . 'первое найденное расстояние фиксируется, хотя оно может быть не кратчайшим.</p>'];

// --- file makers -----------------------------------------------------------------------------

function make_pdf(array $lecture): string {
    [$title, $parts] = $lecture;
    $pdf = new pdf();
    $pdf->setPrintHeader(false);
    $pdf->setPrintFooter(false);
    $pdf->SetTitle($title);
    $pdf->AddPage();
    $pdf->SetFont('freesans', '', 11);
    $html = '<h1>' . s($title) . '</h1>';
    foreach ($parts as [$h, $p]) {
        $html .= '<h3>' . s($h) . '</h3><p>' . s($p) . '</p>';
    }
    $pdf->writeHTML($html);
    return $pdf->Output('', 'S');
}

function make_docx(array $lecture): string {
    [$title, $parts] = $lecture;
    $para = fn(string $text, bool $bold = false) => '<w:p><w:r>' . ($bold ? '<w:rPr><w:b/></w:rPr>' : '')
        . '<w:t xml:space="preserve">' . htmlspecialchars($text, ENT_XML1) . '</w:t></w:r></w:p>';
    $body = $para($title, true);
    foreach ($parts as [$h, $p]) {
        $body .= $para($h, true) . $para($p);
    }
    $files = [
        '[Content_Types].xml' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            . '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            . '<Default Extension="xml" ContentType="application/xml"/>'
            . '<Override PartName="/word/document.xml" '
            . 'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            . '</Types>',
        '_rels/.rels' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            . '<Relationship Id="rId1" '
            . 'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            . 'Target="word/document.xml"/></Relationships>',
        'word/document.xml' => '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            . '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            . '<w:body>' . $body . '</w:body></w:document>',
    ];
    $path = tempnam(sys_get_temp_dir(), 'docx');
    $zip = new ZipArchive();
    $zip->open($path, ZipArchive::OVERWRITE);
    foreach ($files as $name => $content) {
        $zip->addFromString($name, $content);
    }
    $zip->close();
    $data = file_get_contents($path);
    unlink($path);
    return $data;
}

// --- helpers ---------------------------------------------------------------------------------

function find_cm(int $courseid, string $modname, string $name): bool {
    global $DB;
    return $DB->record_exists_sql(
        "SELECT cm.id FROM {course_modules} cm
           JOIN {modules} m ON m.id = cm.module
           JOIN {" . $modname . "} i ON i.id = cm.instance
          WHERE cm.course = ? AND m.name = ? AND i.name = ? AND cm.deletioninprogress = 0",
        [$courseid, $modname, $name]
    );
}

/** A draft area of the admin with the given files, for create_module(). */
function draft_with(array $files): int {
    global $USER;
    $draftid = file_get_unused_draft_itemid();
    $context = context_user::instance($USER->id);
    $fs = get_file_storage();
    foreach ($files as $filename => $content) {
        $fs->create_file_from_string([
            'contextid' => $context->id, 'component' => 'user', 'filearea' => 'draft',
            'itemid' => $draftid, 'filepath' => '/', 'filename' => $filename,
        ], $content);
    }
    return $draftid;
}

function add_module(stdClass $course, int $section, string $modname, string $name, array $extra): void {
    if (find_cm($course->id, $modname, $name)) {
        echo "exists: $name\n";
        return;
    }
    create_module((object) ([
        'modulename' => $modname,
        'course' => $course->id,
        'section' => $section,
        'visible' => 1,
        'name' => $name,
        'introeditor' => ['text' => '', 'format' => FORMAT_HTML, 'itemid' => 0],
    ] + $extra));
    echo "added: $name\n";
}

// --- materials -------------------------------------------------------------------------------

$course = $DB->get_record('course', ['shortname' => SHORTNAME]);
if (!$course) {
    fwrite(STDERR, "course " . SHORTNAME . " not found: run moodle/asd_course.php first\n");
    exit(1);
}

$resource = ['display' => RESOURCELIB_DISPLAY_AUTO, 'printintro' => 0, 'showsize' => 1, 'showtype' => 1];
add_module($course, 7, 'resource', 'Лекция 1. Графы и их обходы (PDF)',
    $resource + ['files' => draft_with(['lecture-1-graphs.pdf' => make_pdf($graphs)])]);
add_module($course, 8, 'resource', 'Лекция 2. Кратчайшие пути (DOCX)',
    $resource + ['files' => draft_with(['lecture-2-shortest-paths.docx' => make_docx($paths)])]);
add_module($course, 9, 'folder', 'Практические занятия',
    ['files' => draft_with(['mst-theses.pdf' => make_pdf($mst)]), 'display' => 0, 'showexpanded' => 1,
        'showdownloadfolder' => 1, 'forcedownload' => 1]);
add_module($course, 8, 'page', $practice_page[0], [
    'content' => $practice_page[1],
    'contentformat' => FORMAT_HTML,
    'display' => RESOURCELIB_DISPLAY_OPEN,
    'printintro' => 0,
    'printlastmodified' => 1,
    'revision' => 1,
]);
