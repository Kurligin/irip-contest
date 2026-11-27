#include <iostream>
using namespace std;

int main() {
    int q;
    cin >> q;
    for (int i = 0; i < q; i++) {
        long long n;
        cin >> n;
        long long l = 0, r = n, ans = 0;
        while (l <= r) {
            long long m = (l + r) / 2;
            if (m * m <= n) {
                ans = m;
                l = m + 1;
            } else {
                r = m - 1;
            }
        }
        cout << ans << endl;
    }
}
