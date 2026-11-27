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
        int lo = 0, hi = n - 1, ans = -1;
        while (lo <= hi) {
            int mid = (lo + hi) / 2;
            if (a[mid] == x) {  // any occurrence, not the first one
                ans = mid + 1;
                break;
            }
            if (a[mid] < x) lo = mid + 1;
            else hi = mid - 1;
        }
        cout << ans << (k + 1 < q ? ' ' : '\n');
    }
    return 0;
}
