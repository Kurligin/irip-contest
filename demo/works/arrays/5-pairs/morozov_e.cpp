#include <iostream>
#include <map>
using namespace std;

int main() {
    int n;
    long long s;
    cin >> n >> s;
    map<long long, int> cnt;
    long long ans = 0;
    for (int i = 0; i < n; i++) {
        long long x;
        cin >> x;
        if (cnt.count(s - x)) ans += cnt[s - x];
        cnt[x]++;
    }
    cout << ans << endl;
    return 0;
}
