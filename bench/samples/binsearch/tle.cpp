#include <iostream>
#include <vector>
using namespace std;

int main() {
    ios::sync_with_stdio(false);
    cin.tie(nullptr);
    int n;
    cin >> n;
    vector<long long> a(n);
    for (int i = 0; i < n; i++) cin >> a[i];
    int q;
    cin >> q;
    for (int k = 0; k < q; k++) {
        long long x;
        cin >> x;
        int ans = -1;
        for (int i = 0; i < n; i++)  // linear search: O(n) per query
            if (a[i] == x) {
                ans = i + 1;
                break;
            }
        cout << ans << (k + 1 < q ? ' ' : '\n');
    }
    return 0;
}
