/**
 * Root Expo Router Stack Layout
 * Wraps the entire app in SafeAreaProvider, ScreenErrorBoundary, and MerchantProvider.
 */

import React from "react";
import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { SafeAreaProvider } from "react-native-safe-area-context";
import { ActivityIndicator, View } from "react-native";
import { useFonts } from "expo-font";
import Ionicons from "@expo/vector-icons/Ionicons";

import { ScreenErrorBoundary } from "@/components/ScreenErrorBoundary";
import { MerchantProvider } from "@/context/MerchantContext";
import { Colors } from "@/theme/tokens";

export default function RootLayout() {
  const [fontsLoaded, fontError] = useFonts({
    ...Ionicons.font,
  });

  if (!fontsLoaded && !fontError) {
    return (
      <View
        style={{
          flex: 1,
          alignItems: "center",
          justifyContent: "center",
          backgroundColor: Colors.navy,
        }}
      >
        <ActivityIndicator size="large" color={Colors.cyan} />
      </View>
    );
  }

  return (
    <SafeAreaProvider>
      <ScreenErrorBoundary>
        <MerchantProvider>
          <StatusBar style="light" backgroundColor={Colors.navy} />
          <Stack
            screenOptions={{
              headerStyle: { backgroundColor: Colors.navy },
              headerTintColor: Colors.textOnDark,
              headerTitleStyle: { fontWeight: "700", fontSize: 17 },
              headerShadowVisible: false,
              contentStyle: { backgroundColor: Colors.background },
            }}
          >
            <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
            <Stack.Screen
              name="gap-filling"
              options={{ title: "Smart Gap-Filling" }}
            />
            <Stack.Screen
              name="what-worked"
              options={{ title: "What Worked?" }}
            />
            <Stack.Screen
              name="draft/[id]/index"
              options={{ title: "Reorder Draft Details" }}
            />
            <Stack.Screen
              name="draft/[id]/edit"
              options={{ title: "Edit Quantities & Price" }}
            />
            <Stack.Screen
              name="draft/[id]/approve"
              options={{ title: "Approval Confirmation" }}
            />
            <Stack.Screen
              name="draft/[id]/cancel"
              options={{ title: "Cancel Reorder Action" }}
            />
            <Stack.Screen
              name="draft/[id]/status"
              options={{ title: "Action Status & Dispatch" }}
            />
            <Stack.Screen
              name="draft/[id]/audit"
              options={{ title: "Draft Audit History" }}
            />
            <Stack.Screen
              name="transaction/[id]"
              options={{ title: "Transaction Details" }}
            />
            <Stack.Screen
              name="settings"
              options={{ title: "Merchant Settings" }}
            />
          </Stack>
        </MerchantProvider>
      </ScreenErrorBoundary>
    </SafeAreaProvider>
  );
}
