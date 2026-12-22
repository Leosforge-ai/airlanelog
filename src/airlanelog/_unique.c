#define PY_SSIZE_T_CLEAN
#include <Python.h>

// Run only after msgspec validates syntax. No string values are materialized.
// Return None for escaped keys, large objects or deep nesting (Python path).
static PyObject *unique(PyObject *self, PyObject *payload) {
    const char *s = PyBytes_AsString(payload);
    if (!s) return NULL;
    const char *end = s + PyBytes_GET_SIZE(payload);
    struct field { const char *start; Py_ssize_t size; } fields[512];
    int bases[64], depth = 0, used = 0;
    while (s < end) {
        char c = *s++;
        if (c == '{') {
            if (depth == 64) Py_RETURN_NONE;
            bases[depth++] = used;
        } else if (c == '}') {
            if (!depth) Py_RETURN_NONE;
            used = bases[--depth];
        } else if (c == '"') {
            const char *start = s;
            int escaped = 0;
            while (s < end && *s != '"') {
                if (*s++ == '\\') {
                    if (s == end) Py_RETURN_NONE;
                    escaped = 1;
                    s++;
                }
            }
            if (s == end) Py_RETURN_NONE;
            Py_ssize_t n = s++ - start;
            while (s < end && (unsigned char)*s <= 32) s++;
            if (s == end || *s != ':') continue;
            if (escaped || !depth || used == 512) Py_RETURN_NONE;
            for (int i = bases[depth-1]; i < used; i++)
                if (fields[i].size == n && !memcmp(fields[i].start,start,n))
                    Py_RETURN_FALSE;
            fields[used++] = (struct field){start,n};
        }
    }
    Py_RETURN_TRUE;
}
static PyMethodDef methods[] = {{"unique", unique, METH_O, NULL}, {NULL}};
static struct PyModuleDef module = {PyModuleDef_HEAD_INIT, "_unique", NULL, -1, methods};
PyMODINIT_FUNC PyInit__unique(void) { return PyModule_Create(&module); }
