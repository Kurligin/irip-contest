#include <iostream>
#include <vector>
using namespace std;

vector<long long> a, buf;

void merge_sort(int l, int r) {  // sorts a[l..r)
    if (r - l <= 1) return;
    int m = (l + r) / 2;
    merge_sort(l, m);
    merge_sort(m, r);
    int i = l, j = m, k = l;
    while (i < m && j < r) {
        if (a[i] < a[j]) buf[k++] = a[i++];
        else if (a[j] < a[i]) buf[k++] = a[j++];
        else {  // equal elements: one copy is kept, both indices move
            buf[k++] = a[i++];
            j++;
        }
    }
    while (i < m) buf[k++] = a[i++];
    while (j < r) buf[k++] = a[j++];
    for (int t = l; t < r; t++) a[t] = buf[t];
}

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    a.resize(n);
    buf.resize(n);
    for (int i = 0; i < n; i++) cin >> a[i];
    merge_sort(0, n);
    for (int i = 0; i < n; i++) cout << a[i] << ' ';
    cout << "\n";
    return 0;
}
